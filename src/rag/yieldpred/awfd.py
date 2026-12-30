"""Phát hiện lô bất thường trên bộ ST-AWFD (chuỗi thời gian cảm biến).

Mỗi MaterialID được tóm tắt thành một dòng: thống kê của từng cảm biến trong từng
bước. Tập học (is_test = 0) chỉ có lô bình thường, nên đây là bài toán phát hiện
bất thường: học phân bố "bình thường" rồi chấm độ lệch của lô kiểm tra. Nhãn của
tập kiểm tra chỉ dùng để đánh giá, không dùng để học hay đặt ngưỡng.
Bộ dữ liệu không có yield và không có ngày giờ.
Giấy phép dữ liệu: CC BY-NC-SA 4.0 (không dùng cho mục đích thương mại).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import KFold
from sklearn.neighbors import NearestNeighbors

REFERENCE = ["materialid", "stepid", "duration_ms", "target", "is_test"]
MIN_POSITIVES = 30


def load_awfd(path: str | Path) -> pd.DataFrame:
    """Đọc CSV; tên 5 cột tham chiếu không phân biệt hoa thường."""
    frame = pd.read_csv(path, sep=None, engine="python")
    frame = frame.rename(columns={c: c.lower() for c in frame.columns if c.lower() in REFERENCE})
    missing = set(REFERENCE) - set(frame.columns)
    if missing:
        raise ValueError(f"File thiếu cột {sorted(missing)}; 8 cột đầu: {list(frame.columns[:8])}")
    return frame


def summarize(frame: pd.DataFrame):
    """Trả về (X, y, is_test), mỗi dòng là một MaterialID."""
    mixed = frame.groupby("materialid")[["target", "is_test"]].nunique().max()
    if (mixed > 1).any():
        raise ValueError(f"Một MaterialID có nhiều giá trị: {list(mixed[mixed > 1].index)}")
    sensors = [c for c in frame.columns
               if c not in REFERENCE and pd.api.types.is_numeric_dtype(frame[c])
               and not str(c).lower().startswith("unnamed")]
    ordered = frame.sort_values(["materialid", "stepid", "duration_ms"])
    groups = ordered.groupby(["materialid", "stepid"])
    stats = groups[sensors].agg(["mean", "std", "min", "max"])
    change = groups[sensors].last() - groups[sensors].first()
    change.columns = pd.MultiIndex.from_product([change.columns, ["change"]])
    table = stats.join(change).unstack("stepid")
    table.columns = [f"{sensor}_step{step}_{stat}" for sensor, stat, step in table.columns]
    info = frame.groupby("materialid")[["target", "is_test"]].first().loc[table.index]
    return table, info.target.astype(int).to_numpy(), info.is_test.astype(bool).to_numpy()


def _scale(train: pd.DataFrame, other: pd.DataFrame) -> np.ndarray:
    """Độ lệch so với lô bình thường (median/IQR của tập học); ô trống coi như không lệch."""
    spread = (train.quantile(0.75) - train.quantile(0.25)) / 1.349
    spread = spread.where(spread > 1e-9, train.std())
    spread = spread.where(spread > 1e-9, 1.0)
    return ((other - train.median()) / spread).clip(-10, 10).fillna(0).to_numpy()


def _scores(train: np.ndarray, other: np.ndarray, seed: int) -> dict[str, np.ndarray]:
    neighbors = NearestNeighbors(n_neighbors=min(5, len(train))).fit(train)
    forest = IsolationForest(n_estimators=300, random_state=seed).fit(train)
    top = min(10, train.shape[1])
    return {
        "knn": neighbors.kneighbors(other)[0].mean(axis=1),
        "isolation_forest": -forest.score_samples(other),
        "max_deviation": np.sort(np.abs(other), axis=1)[:, -top:].mean(axis=1),
    }


@dataclass
class FaultResult:
    metrics: dict
    predictions: pd.DataFrame
    features: pd.DataFrame
    test_table: pd.DataFrame


def detect(X: pd.DataFrame, y: np.ndarray, is_test: np.ndarray,
           false_alarm: float = 0.05, seed: int = 42) -> FaultResult:
    """Điểm chính là khoảng cách kNN; hai bộ phát hiện còn lại chỉ để đối chiếu."""
    X_train, X_test, y_test = X[(~is_test) & (y == 0)], X[is_test], y[is_test]
    if len(X_train) < 50 or len(np.unique(y_test)) < 2:
        raise ValueError(f"Cần ít nhất 50 lô bình thường để học (đang có {len(X_train)}) và tập kiểm tra "
                         f"có cả hai loại (bất thường {y_test.sum()}/{len(y_test)})")
    # Bỏ cột hiếm (bước tuỳ chọn) hoặc không đổi trong tập học.
    usable = X_train.columns[(X_train.notna().mean() >= 0.5) & (X_train.nunique() > 1)]
    X_train, X_test = X_train[usable], X_test[usable]

    # Điểm "bình thường" để so sánh được tính chéo, tránh một lô tự làm láng giềng của mình.
    reference: dict[str, np.ndarray] = {}
    for fit_index, held_index in KFold(5, shuffle=True, random_state=seed).split(X_train):
        fit, held = X_train.iloc[fit_index], X_train.iloc[held_index]
        for name, values in _scores(_scale(fit, fit), _scale(fit, held), seed).items():
            reference.setdefault(name, np.zeros(len(X_train)))[held_index] = values

    z_test = _scale(X_train, X_test)
    test = _scores(_scale(X_train, X_train), z_test, seed)
    score = test["knn"]
    threshold = np.quantile(reference["knn"], 1 - false_alarm)
    alarm = score > threshold

    abnormal = y_test == 1
    positives = int(abnormal.sum())
    order = pd.Series(score).rank(ascending=False, method="min").astype(int).to_numpy()
    metrics = {
        "train_lots": int(len(X_train)), "test_lots": int(len(y_test)), "test_abnormal": positives,
        "features": int(len(usable)), "target_false_alarm": false_alarm,
        "tp": int((alarm & abnormal).sum()), "fp": int((alarm & ~abnormal).sum()),
        "fn": int((~alarm & abnormal).sum()), "tn": int((~alarm & ~abnormal).sum()),
        "test_pr_auc": float(average_precision_score(y_test, score)),
        "test_roc_auc": float(roc_auc_score(y_test, score)),
        "per_detector_roc_auc": {n: float(roc_auc_score(y_test, v)) for n, v in test.items()},
    }
    if positives < MIN_POSITIVES:
        metrics["abnormal_ranks"] = sorted(order[abnormal].tolist())

    predictions = pd.DataFrame({"materialid": X_test.index, "abnormal": y_test, "score": score,
                                "alarm": alarm.astype(int), "rank": order})
    predictions = predictions.sort_values("rank", ignore_index=True)
    # Chỉ để giải thích: cột nào lệch ở lô bất thường nhiều hơn ở lô bình thường.
    deviation = np.abs(z_test)
    features = pd.DataFrame({"feature": usable,
                             "abnormal_deviation": deviation[abnormal].mean(axis=0),
                             "normal_deviation": deviation[~abnormal].mean(axis=0)})
    features["difference"] = features.abnormal_deviation - features.normal_deviation
    features = features.sort_values("difference", ascending=False, ignore_index=True)
    return FaultResult(metrics, predictions, features, X_test.assign(abnormal=y_test))


def to_markdown(result: FaultResult) -> str:
    m = result.metrics
    rate = m["test_abnormal"] / m["test_lots"]
    lines = [
        "# Phát hiện lô bất thường trên ST-AWFD", "",
        f"- Học: {m['train_lots']} lô bình thường, {m['features']} đặc trưng",
        f"- Kiểm tra: {m['test_lots']} lô, trong đó {m['test_abnormal']} bất thường ({rate:.1%})",
        f"- Ngưỡng đặt để báo nhầm khoảng {m['target_false_alarm']:.0%} lô bình thường",
        f"- Kết quả: bắt {m['tp']}/{m['test_abnormal']} lô bất thường; báo nhầm "
        f"{m['fp']}/{m['fp'] + m['tn']} lô bình thường ({m['fp'] / (m['fp'] + m['tn']):.1%})",
        f"- PR-AUC: {m['test_pr_auc']:.3f} (đoán ngẫu nhiên: {rate:.3f}); ROC-AUC: {m['test_roc_auc']:.3f}",
        "- ROC-AUC từng bộ phát hiện: "
        + ", ".join(f"{n} {v:.3f}" for n, v in m["per_detector_roc_auc"].items()),
    ]
    if "abnormal_ranks" in m:
        lines += ["", f"**Chỉ có {m['test_abnormal']} lô bất thường nên các chỉ số trên không đủ tin cậy.** "
                  f"Thứ hạng của chúng trong {m['test_lots']} lô (1 = lệch nhất): "
                  + ", ".join(map(str, m["abnormal_ranks"]))]
    lines += ["", "Đặc trưng lệch nhiều hơn ở lô bất thường (đơn vị: độ lệch chuẩn của lô bình thường; "
              "dùng nhãn kiểm tra, chỉ để giải thích):", "",
              "| Đặc trưng | Lô bất thường | Lô bình thường |", "|---|---:|---:|"]
    lines += [f"| {r.feature} | {r.abnormal_deviation:.2f} | {r.normal_deviation:.2f} |"
              for r in result.features.head(10).itertuples()]
    return "\n".join(lines)
