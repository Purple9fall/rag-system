"""Dự đoán pass/fail và yield theo tuần trên bộ UCI SECOM.

Chia theo thời gian: học trên phần cũ, kiểm tra trên phần mới. Mọi bước xử lý
(bỏ cột, điền thiếu, chọn đặc trưng, chọn model, chọn ngưỡng) chỉ dùng tập học.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_selection import SelectKBest, f_classif
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def load_secom(data_path: str | Path, labels_path: str | Path):
    """Trả về (X, y, time), đã xếp theo thời gian. y = 1 là fail."""
    features = pd.read_csv(data_path, sep=r"\s+", header=None)
    features.columns = [f"f{i:03d}" for i in range(features.shape[1])]
    labels = pd.read_csv(labels_path, sep=r"\s+", header=None, names=["label", "time"])
    if len(features) != len(labels):
        raise ValueError(f"Số dòng không khớp: dữ liệu {len(features)}, nhãn {len(labels)}")
    if not set(labels.label.unique()) <= {-1, 1}:
        raise ValueError("Nhãn phải là -1 (pass) hoặc 1 (fail)")
    time = pd.to_datetime(labels.time, format="%d/%m/%Y %H:%M:%S")
    return _sort_by_time(features, labels.label, time)


def load_secom_csv(path: str | Path):
    """Bản gộp một file: cột 'Time', các cột số đo và cột 'Pass/Fail' (-1 pass, 1 fail)."""
    frame = pd.read_csv(path)
    missing = {"Time", "Pass/Fail"} - set(frame.columns)
    if missing:
        raise ValueError(f"File thiếu cột {sorted(missing)}; 5 cột đầu: {list(frame.columns[:5])}")
    features = frame.drop(columns=["Time", "Pass/Fail"])
    features.columns = [f"f{i:03d}" for i in range(features.shape[1])]
    if not set(frame["Pass/Fail"].unique()) <= {-1, 1}:
        raise ValueError("Cột 'Pass/Fail' phải là -1 (pass) hoặc 1 (fail)")
    return _sort_by_time(features, frame["Pass/Fail"], pd.to_datetime(frame["Time"]))


def _sort_by_time(features, label, time):
    order = np.argsort(time.to_numpy(), kind="stable")
    y = (label.to_numpy() == 1).astype(int)
    return (features.iloc[order].reset_index(drop=True), y[order],
            time.iloc[order].reset_index(drop=True))


class UsableColumns(BaseEstimator, TransformerMixin):
    """Bỏ cột thiếu quá nhiều hoặc không đổi (xét trên tập học)."""

    def __init__(self, max_missing: float = 0.5):
        self.max_missing = max_missing

    def fit(self, X, y=None):
        self.columns_ = [c for c in X.columns
                         if X[c].isna().mean() <= self.max_missing and X[c].nunique() > 1]
        return self

    def transform(self, X):
        return X[self.columns_]


def _candidates(k: int, seed: int):
    # Không dùng class_weight: cần xác suất sát tỉ lệ thật để suy ra yield.
    models = {
        "logistic": LogisticRegression(C=0.05, max_iter=5000),
        "random_forest": RandomForestClassifier(
            n_estimators=300, min_samples_leaf=5, random_state=seed, n_jobs=-1),
    }
    for name, model in models.items():
        yield name, Pipeline([
            ("usable", UsableColumns()),
            ("impute", SimpleImputer(strategy="median").set_output(transform="pandas")),
            ("select", SelectKBest(f_classif, k=k).set_output(transform="pandas")),
            ("scale", StandardScaler().set_output(transform="pandas")),
            ("model", model),
        ])


@dataclass
class YieldResult:
    model_name: str
    metrics: dict
    weekly: pd.DataFrame
    features: pd.DataFrame  # đặc trưng được chọn, kèm độ quan trọng trong model
    predictions: pd.DataFrame


def train_and_evaluate(X: pd.DataFrame, y: np.ndarray, time: pd.Series,
                       test_fraction: float = 0.2, k: int = 40, seed: int = 42,
                       alarm_rate: float = 0.2) -> YieldResult:
    cut = int(len(y) * (1 - test_fraction))
    X_train, X_test, y_train, y_test = X.iloc[:cut], X.iloc[cut:], y[:cut], y[cut:]
    if y_train.sum() < 10 or y_test.sum() < 1:
        raise ValueError("Quá ít mẫu fail trong tập học hoặc tập kiểm tra")
    k = min(k, len(UsableColumns().fit(X_train).columns_))

    best = None
    for name, pipeline in _candidates(k, seed):
        truth, scores = [], []
        for past, future in TimeSeriesSplit(5).split(X_train):
            if len(np.unique(y_train[past])) < 2:
                continue
            fitted = clone(pipeline).fit(X_train.iloc[past], y_train[past])
            truth.extend(y_train[future])
            scores.extend(fitted.predict_proba(X_train.iloc[future])[:, 1])
        cv_ap = average_precision_score(truth, scores)
        if best is None or cv_ap > best[0]:
            best = (cv_ap, name, pipeline, np.array(truth), np.array(scores))
    cv_ap, name, pipeline, truth, scores = best

    # Ngưỡng theo ngân sách kiểm tra lại, lấy từ dự đoán ngoài mẫu của tập học.
    # (Tối ưu F2 trên dữ liệu tín hiệu yếu sẽ chọn ngưỡng báo động gần như mọi mẫu.)
    threshold = np.quantile(scores, 1 - alarm_rate)
    pipeline.fit(X_train, y_train)
    probability = pipeline.predict_proba(X_test)[:, 1]
    tn, fp, fn, tp = confusion_matrix(y_test, probability >= threshold, labels=[0, 1]).ravel()

    predictions = pd.DataFrame({"time": time.iloc[cut:].to_numpy(), "fail": y_test,
                                "fail_probability": probability})
    weekly = predictions.groupby(predictions.time.dt.to_period("W")).agg(
        samples=("fail", "size"), actual=("fail", "mean"), predicted=("fail_probability", "mean"))
    weekly["actual_yield"] = 1 - weekly.pop("actual")
    weekly["predicted_yield"] = 1 - weekly.pop("predicted")
    weekly = weekly.reset_index(names="week")
    weekly["week"] = weekly.week.astype(str)

    def weekly_error(estimate):
        return float(np.average(np.abs(weekly.actual_yield - estimate), weights=weekly.samples))

    model = pipeline.named_steps["model"]
    importance = model.coef_[0] if name == "logistic" else model.feature_importances_
    features = pd.DataFrame({"feature": pipeline.named_steps["select"].get_feature_names_out(),
                             "importance": importance})
    features = features.sort_values("importance", key=np.abs, ascending=False, ignore_index=True)

    # Khoảng tin cậy bootstrap 95%: cho thấy PR-AUC bấp bênh thế nào khi có ít mẫu fail.
    rng = np.random.default_rng(seed)
    boot = [average_precision_score(y_test[i], probability[i])
            for i in rng.integers(0, len(y_test), (1000, len(y_test))) if y_test[i].any()]
    low, high = np.percentile(boot, [2.5, 97.5])

    metrics = {
        "train_samples": int(cut), "test_samples": int(len(y_test)),
        "train_fail_rate": float(y_train.mean()), "test_fail_rate": float(y_test.mean()),
        "cv_pr_auc": float(cv_ap),
        "test_pr_auc": float(average_precision_score(y_test, probability)),
        "test_pr_auc_low": float(low), "test_pr_auc_high": float(high),
        "alarm_rate_target": float(alarm_rate),
        "alarm_rate_test": float((tp + fp) / len(y_test)),
        "test_roc_auc": float(roc_auc_score(y_test, probability)) if len(np.unique(y_test)) == 2 else None,
        "threshold": float(threshold), "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn),
        "weekly_yield_mae": weekly_error(weekly.predicted_yield),
        "baseline_yield_mae": weekly_error(1 - y_train.mean()),
    }
    return YieldResult(name, metrics, weekly, features, predictions)


def to_markdown(result: YieldResult) -> str:
    m = result.metrics
    roc = "n/a" if m["test_roc_auc"] is None else f"{m['test_roc_auc']:.3f}"
    lines = [
        "# Yield prediction trên SECOM", "",
        f"- Học: {m['train_samples']} mẫu (fail {m['train_fail_rate']:.1%}), "
        f"kiểm tra (phần mới hơn): {m['test_samples']} mẫu (fail {m['test_fail_rate']:.1%})",
        f"- Model chọn theo kiểm tra chéo theo thời gian: {result.model_name} (PR-AUC {m['cv_pr_auc']:.3f})",
        f"- PR-AUC kiểm tra: {m['test_pr_auc']:.3f} (đoán ngẫu nhiên: {m['test_fail_rate']:.3f}), "
        f"khoảng tin cậy 95%: {m['test_pr_auc_low']:.3f} đến {m['test_pr_auc_high']:.3f}",
        f"- ROC-AUC kiểm tra: {roc}",
        f"- Tại ngưỡng {m['threshold']:.3f}: báo động {m['alarm_rate_test']:.0%} số mẫu "
        f"(mục tiêu {m['alarm_rate_target']:.0%}), bắt {m['tp']}/{m['tp'] + m['fn']} mẫu fail, "
        f"báo nhầm {m['fp']} mẫu",
        f"- Sai số yield theo tuần: model {m['weekly_yield_mae']:.3f}, "
        f"mốc so sánh (giữ nguyên yield của tập học) {m['baseline_yield_mae']:.3f}",
    ]
    if m["weekly_yield_mae"] >= m["baseline_yield_mae"]:
        lines.append("- **Model dự đoán yield KHÔNG tốt hơn mốc so sánh.**")
    lines += ["", "| Tuần | Số mẫu | Yield thật | Yield dự đoán |", "|---|---:|---:|---:|"]
    lines += [f"| {r.week} | {r.samples} | {r.actual_yield:.1%} | {r.predicted_yield:.1%} |"
              for r in result.weekly.itertuples()]
    return "\n".join(lines)
