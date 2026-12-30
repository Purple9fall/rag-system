"""Dự đoán yield từng wafer (hồi quy) trên bộ Semiconductor Yield Forecasting.

Chia theo lô và thời gian: học trên các lô cũ, kiểm tra trên các lô mới. Wafer cùng
lô không bao giờ nằm ở cả hai phía. Model chỉ được coi là có ích nếu hơn mốc
"trung bình yield theo technology node".
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

TARGET = "yield"
LOT = "lot_id"
ID_COLUMNS = ["lot_id", "wafer_id", "process_date"]
CATEGORICAL = ["product_type", "technology_node", "etch_tool", "litho_tool",
               "deposition_tool", "implant_tool"]
# Chỉ đo được khi kiểm tra/đo điện wafer: dùng chúng thì không còn là dự báo sớm.
INSPECTION = ["defect_count", "defect_density", "vth", "leakage_current", "resistance"]


def load_semiconductor(path: str | Path) -> pd.DataFrame:
    """Đọc CSV, xếp theo (ngày, lô, wafer)."""
    frame = pd.read_csv(path)
    missing = set(ID_COLUMNS + CATEGORICAL + [TARGET]) - set(frame.columns)
    if missing:
        raise ValueError(f"File thiếu cột {sorted(missing)}; 5 cột đầu: {list(frame.columns[:5])}")
    frame = frame[frame[TARGET].notna()].copy()
    frame["process_date"] = pd.to_datetime(frame["process_date"])
    return frame.sort_values(["process_date", LOT, "wafer_id"], ignore_index=True)


def feature_sets(frame: pd.DataFrame) -> dict[str, list[str]]:
    everything = [c for c in frame.columns if c not in ID_COLUMNS + [TARGET]]
    return {"process": [c for c in everything if c not in INSPECTION], "with_inspection": everything}


def _candidates(columns: list[str], seed: int):
    categorical = [c for c in columns if c in CATEGORICAL]
    numeric = [c for c in columns if c not in CATEGORICAL]
    models = {
        "ridge": Ridge(alpha=1.0),
        "random_forest": RandomForestRegressor(
            n_estimators=300, min_samples_leaf=3, max_features=0.5, random_state=seed, n_jobs=-1),
    }
    for name, model in models.items():
        prepare = ColumnTransformer([
            ("categorical", OneHotEncoder(handle_unknown="ignore"), categorical),
            ("numeric", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), numeric),
        ])
        yield name, Pipeline([("prepare", prepare), ("model", model)])


def _cross_validate(train: pd.DataFrame, columns: list[str], seed: int):
    """Chọn model bằng cửa sổ mở rộng theo lô: học lô cũ, chấm lô kế tiếp."""
    lots = train[LOT].unique()  # đã theo thời gian
    best = None
    for name, pipeline in _candidates(columns, seed):
        errors = []
        for past, future in TimeSeriesSplit(5).split(lots):
            fit_rows, score_rows = train[LOT].isin(lots[past]), train[LOT].isin(lots[future])
            fitted = clone(pipeline).fit(train.loc[fit_rows, columns], train.loc[fit_rows, TARGET])
            errors.extend(np.abs(fitted.predict(train.loc[score_rows, columns]) - train.loc[score_rows, TARGET]))
        score = float(np.mean(errors))
        if best is None or score < best[0]:
            best = (score, name, pipeline)
    return best


@dataclass
class SemiconductorResult:
    metrics: dict
    predictions: pd.DataFrame
    importance: pd.DataFrame  # permutation importance trên lô kiểm tra, theo từng bộ đặc trưng
    low_yield_table: pd.DataFrame  # đầu vào cho scripts/rootcause.py


def train_and_evaluate(frame: pd.DataFrame, test_fraction: float = 0.2, seed: int = 42,
                       low_quantile: float = 0.2) -> SemiconductorResult:
    lots = frame[LOT].unique()
    cut = int(len(lots) * (1 - test_fraction))
    if cut < 6 or len(lots) - cut < 2:
        raise ValueError(f"Cần nhiều lô hơn (hiện có {len(lots)})")
    in_train = frame[LOT].isin(lots[:cut])
    train, test = frame[in_train], frame[~in_train]
    truth = test[TARGET].to_numpy()

    node_mean = train.groupby("technology_node")[TARGET].mean()
    baselines = {
        "global_mean": np.full(len(test), train[TARGET].mean()),
        "node_mean": test["technology_node"].map(node_mean).fillna(train[TARGET].mean()).to_numpy(),
    }

    def scores(prediction):
        return {"mae": float(mean_absolute_error(truth, prediction)),
                "rmse": float(np.sqrt(mean_squared_error(truth, prediction))),
                "r2": float(r2_score(truth, prediction))}

    metrics = {
        "train_lots": int(cut), "test_lots": int(len(lots) - cut),
        "train_wafers": int(len(train)), "test_wafers": int(len(test)),
        "baselines": {name: scores(p) for name, p in baselines.items()},
        "models": {},
    }
    predictions = test[["lot_id", "wafer_id", "technology_node", TARGET]].reset_index(drop=True)
    predictions["node_mean"] = baselines["node_mean"]
    importance = []
    rng = np.random.default_rng(seed)
    test_lots = test[LOT].to_numpy()
    lot_rows = [np.flatnonzero(test_lots == lot) for lot in lots[cut:]]
    resamples = rng.integers(0, len(lot_rows), (2000, len(lot_rows)))

    for set_name, columns in feature_sets(frame).items():
        cv_mae, model_name, pipeline = _cross_validate(train, columns, seed)
        pipeline.fit(train[columns], train[TARGET])
        prediction = pipeline.predict(test[columns])
        predictions[set_name] = prediction
        # Mức giảm sai số so với mốc theo node. Lấy mẫu lại theo lô vì wafer cùng lô không độc lập.
        gain = np.abs(truth - baselines["node_mean"]) - np.abs(truth - prediction)
        boot = [gain[np.concatenate([lot_rows[i] for i in picked])].mean() for picked in resamples]
        low, high = np.percentile(boot, [2.5, 97.5])
        metrics["models"][set_name] = {
            "model": model_name, "cv_mae": cv_mae, **scores(prediction),
            "gain_vs_node": float(gain.mean()), "gain_low": float(low), "gain_high": float(high),
        }
        result = permutation_importance(pipeline, test[columns], truth, scoring="neg_mean_absolute_error",
                                        n_repeats=10, random_state=seed)
        importance.append(pd.DataFrame({"feature_set": set_name, "feature": columns,
                                        "mae_increase": result.importances_mean}))

    importance = pd.concat(importance).sort_values(
        ["feature_set", "mae_increase"], ascending=[True, False], ignore_index=True)

    # "Yield thấp" xét trong từng node, ngưỡng lấy từ tập học.
    thresholds = train.groupby("technology_node")[TARGET].quantile(low_quantile)
    limit = frame["technology_node"].map(thresholds).fillna(train[TARGET].quantile(low_quantile))
    table = frame[[LOT, *feature_sets(frame)["process"]]].assign(low_yield=(frame[TARGET] < limit).astype(int))
    return SemiconductorResult(metrics, predictions, importance, table)


def to_markdown(result: SemiconductorResult) -> str:
    m = result.metrics
    labels = {"process": "Chỉ thông số quy trình", "with_inspection": "Thêm số đo sau kiểm tra"}
    lines = [
        "# Yield prediction trên Semiconductor Yield", "",
        f"Học: {m['train_lots']} lô ({m['train_wafers']} wafer). "
        f"Kiểm tra: {m['test_lots']} lô mới hơn ({m['test_wafers']} wafer).", "",
        "| Cách dự đoán | MAE | RMSE | R² |", "|---|---:|---:|---:|",
    ]
    rows = [("Mốc: trung bình chung", m["baselines"]["global_mean"]),
            ("Mốc: trung bình theo node", m["baselines"]["node_mean"])]
    rows += [(f"{labels[k]} ({v['model']})", v) for k, v in m["models"].items()]
    lines += [f"| {name} | {v['mae']:.4f} | {v['rmse']:.4f} | {v['r2']:.3f} |" for name, v in rows]
    lines.append("")
    for key, v in m["models"].items():
        verdict = "hơn mốc theo node" if v["gain_low"] > 0 else "**KHÔNG chứng minh được là hơn mốc theo node**"
        lines.append(f"- {labels[key]}: giảm MAE {v['gain_vs_node']:.4f} "
                     f"(khoảng 95%: {v['gain_low']:.4f} đến {v['gain_high']:.4f}), {verdict}.")
    for key in m["models"]:
        top = result.importance[result.importance.feature_set == key].head(8)
        lines += ["", f"## Đặc trưng model dựa vào: {labels[key].lower()}", "",
                  "| Cột | MAE tăng khi xáo trộn |", "|---|---:|"]
        lines += [f"| {r.feature} | {r.mae_increase:.4f} |" for r in top.itertuples()]
    lines += ["", "Đây là liên quan thống kê, chưa phải nguyên nhân."]
    return "\n".join(lines)
