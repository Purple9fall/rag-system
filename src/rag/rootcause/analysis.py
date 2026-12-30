"""Phân tích nguyên nhân gốc của lỗi wafer từ bảng dữ liệu quy trình.

Đầu vào: mỗi dòng là một wafer, gồm các cột thông số quy trình và một cột kết quả lỗi.
Đầu ra: bảng xếp hạng đặc trưng kèm bằng chứng tương quan, permutation importance và SHAP.
Đây là bằng chứng liên quan thống kê, KHÔNG phải kết luận nhân quả.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import shap
from scipy import stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

MIN_PER_CLASS = 10
WEAK_AUC = 0.65
ALPHA = 0.05
# Mức giảm AUC khi xáo trộn một cột. Không có kiểm định ủng hộ thì đòi mức cao hơn,
# vì cột nhiễu cũng có thể đạt khoảng 0.01-0.02.
USEFUL_DROP = 0.01
STANDALONE_DROP = 0.03


@dataclass
class RootCauseResult:
    ranking: pd.DataFrame  # xếp theo mean_abs_shap giảm dần
    auc: float
    n_samples: int
    n_defect: int
    warnings: list[str]


def _bh_adjust(p: np.ndarray) -> np.ndarray:
    """Hiệu chỉnh Benjamini-Hochberg cho nhiều phép kiểm định."""
    order = np.argsort(p)
    scaled = p[order] * len(p) / np.arange(1, len(p) + 1)
    adjusted = np.empty_like(p)
    adjusted[order] = np.minimum(np.minimum.accumulate(scaled[::-1])[::-1], 1.0)
    return adjusted


def _association(values: pd.Series, y: np.ndarray, categorical: bool) -> tuple[float, float]:
    """(độ mạnh liên quan, p-value). Số: Spearman có dấu. Phân loại: Cramér's V."""
    if categorical:
        table = pd.crosstab(values.fillna("(thiếu)"), y)
        if min(table.shape) < 2:
            return 0.0, 1.0
        chi2, p, _, _ = stats.chi2_contingency(table)
        return float(np.sqrt(chi2 / (table.values.sum() * (min(table.shape) - 1)))), float(p)
    mask = values.notna().to_numpy()
    x, t = values[mask].to_numpy(float), y[mask]
    if len(np.unique(x)) < 2 or len(np.unique(t)) < 2:
        return 0.0, 1.0
    rho, p = stats.spearmanr(x, t)
    return float(rho), float(p)


def analyze(data: pd.DataFrame, target: str, positive: str | None = None,
            group: str | None = None, ignore: tuple[str, ...] = (),
            seed: int = 42) -> RootCauseResult:
    """Xếp hạng các cột có liên quan tới lỗi.

    positive: giá trị của cột target được coi là lỗi (bắt buộc nếu target không phải 0/1).
    group: cột lô (lot) để các wafer cùng lô không nằm ở cả tập học và tập kiểm tra.
    """
    for column in (target, *([group] if group else []), *ignore):
        if column not in data.columns:
            raise ValueError(f"Không có cột '{column}'. Các cột hiện có: {list(data.columns)}")
    data = data[data[target].notna()].reset_index(drop=True)

    raw = data[target]
    if positive is None:
        if not set(pd.unique(raw)) <= {0, 1}:
            raise ValueError(f"Cột '{target}' không phải 0/1: hãy chỉ định giá trị được coi là lỗi (positive).")
        y = raw.to_numpy(int)
    else:
        y = (raw.astype(str) == str(positive)).to_numpy(int)
    n_defect = int(y.sum())
    if min(n_defect, len(y) - n_defect) < MIN_PER_CLASS:
        raise ValueError(f"Cần ít nhất {MIN_PER_CLASS} wafer lỗi và {MIN_PER_CLASS} wafer không lỗi "
                         f"(hiện có {n_defect} và {len(y) - n_defect}).")

    features = data.drop(columns=[target, *ignore, *([group] if group else [])])
    warnings = []
    constant = [c for c in features if features[c].nunique(dropna=False) < 2]
    id_like = [c for c in features if c not in constant and not pd.api.types.is_numeric_dtype(features[c])
               and features[c].nunique() > max(20, len(features) // 5)]
    if constant:
        warnings.append(f"Bỏ cột không đổi: {constant}")
    if id_like:
        warnings.append(f"Bỏ cột giống mã định danh: {id_like}")
    features = features.drop(columns=constant + id_like)
    if features.empty:
        raise ValueError("Không còn cột đặc trưng nào để phân tích.")

    names = list(features.columns)
    categorical = {c for c in names if not pd.api.types.is_numeric_dtype(features[c])
                   or pd.api.types.is_bool_dtype(features[c])}
    encoded = pd.DataFrame(index=features.index)
    for column in names:
        if column in categorical:
            encoded[column] = pd.factorize(features[column], sort=True)[0]
        else:
            values = features[column].astype(float).replace([np.inf, -np.inf], np.nan)
            features[column] = values
            encoded[column] = values.fillna(values.median())

    n_splits = min(5, n_defect, len(y) - n_defect)
    if group:
        groups = data[group].astype(str)
        n_splits = min(n_splits, groups.nunique())
        if n_splits < 2:
            raise ValueError(f"Cột '{group}' cần ít nhất 2 lô khác nhau.")
        splits = StratifiedGroupKFold(n_splits, shuffle=True, random_state=seed).split(encoded, y, groups)
    else:
        splits = StratifiedKFold(n_splits, shuffle=True, random_state=seed).split(encoded, y)

    # SHAP và permutation importance đều tính trên phần dữ liệu model chưa học.
    predictions = np.full(len(y), np.nan)
    shap_values = np.zeros((len(y), len(names)))
    permutation = np.zeros(len(names))
    scored_folds = 0
    for train, test in splits:
        if len(np.unique(y[train])) < 2:
            raise ValueError("Một lần chia chỉ có một lớp: cần thêm dữ liệu hoặc thêm lô.")
        model = RandomForestClassifier(n_estimators=200, min_samples_leaf=3,
                                       class_weight="balanced", random_state=seed, n_jobs=-1)
        model.fit(encoded.iloc[train], y[train])
        predictions[test] = model.predict_proba(encoded.iloc[test])[:, 1]
        values = shap.TreeExplainer(model).shap_values(encoded.iloc[test])
        shap_values[test] = values[1] if isinstance(values, list) else values[..., 1]
        if len(np.unique(y[test])) == 2:
            permutation += permutation_importance(
                model, encoded.iloc[test], y[test], scoring="roc_auc",
                n_repeats=5, random_state=seed).importances_mean
            scored_folds += 1
    permutation /= max(1, scored_folds)
    auc = float(roc_auc_score(y, predictions))

    associations = [_association(features[c], y, c in categorical) for c in names]
    q_values = _bh_adjust(np.array([p for _, p in associations]))

    rows = []
    for i, column in enumerate(names):
        direction = ""
        if column in categorical:
            rates = pd.Series(y).groupby(features[column].fillna("(thiếu)").to_numpy()).agg(["mean", "size"])
            rates = rates[rates["size"] >= 5]
            if not rates.empty:
                worst = rates["mean"].idxmax()
                direction = f"tỉ lệ lỗi cao nhất ở '{worst}' ({rates.loc[worst, 'mean']:.0%})"
        elif np.std(shap_values[:, i]) > 0:
            trend = stats.spearmanr(encoded[column], shap_values[:, i])[0]
            if abs(trend) >= 0.3:
                direction = "giá trị cao → tăng nguy cơ" if trend > 0 else "giá trị thấp → tăng nguy cơ"
            else:
                direction = "không đơn điệu"

        significant = q_values[i] < ALPHA
        if auc < WEAK_AUC:
            evidence = "không đủ tin cậy"
        elif significant and permutation[i] > USEFUL_DROP:
            evidence = "mạnh"
        elif significant or permutation[i] > STANDALONE_DROP:
            evidence = "trung bình"
        else:
            evidence = "yếu"
        rows.append({
            "feature": column,
            "mean_abs_shap": float(np.abs(shap_values[:, i]).mean()),
            "permutation_importance": float(permutation[i]),
            "association": associations[i][0],
            "association_type": "Cramér's V" if column in categorical else "Spearman",
            "q_value": float(q_values[i]),
            "direction": direction,
            "evidence": evidence,
        })
    ranking = pd.DataFrame(rows).sort_values("mean_abs_shap", ascending=False, ignore_index=True)

    if auc < WEAK_AUC:
        warnings.append(f"Model gần như không dự đoán được lỗi (AUC={auc:.2f}): không dùng bảng xếp hạng để kết luận.")
    numeric = [c for c in names if c not in categorical]
    if len(numeric) > 1:
        corr = features[numeric].corr(method="spearman").abs()
        pairs = [f"{a} ↔ {b} ({corr.loc[a, b]:.2f})" for i, a in enumerate(numeric)
                 for b in numeric[i + 1:] if corr.loc[a, b] >= 0.8]
        if pairs:
            warnings.append("Các cột đi cùng nhau, SHAP bị chia giữa chúng: " + "; ".join(pairs))
    if group is None:
        warnings.append("Không chỉ định cột lô: nếu wafer cùng lô giống nhau, AUC có thể cao hơn thực tế.")
    warnings.append("Đây là liên quan thống kê, chưa phải nguyên nhân. Cần xác nhận bằng thí nghiệm hoặc kỹ sư quy trình.")
    return RootCauseResult(ranking, auc, len(y), n_defect, warnings)
