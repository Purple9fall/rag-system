"""Dùng file giả cùng định dạng SECOM, không đọc dữ liệu thật."""
import numpy as np
import pandas as pd

from rag.yieldpred.secom import load_secom, load_secom_csv, train_and_evaluate


def make_files(folder, n=600, signal=2.0, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 30))
    fail = rng.random(n) < 1 / (1 + np.exp(-(-3 + signal * X[:, 3])))
    X[rng.random(X.shape) < 0.03] = np.nan
    X[:, 7] = 1.0                      # cột không đổi
    X[: int(n * 0.8), 9] = np.nan      # cột thiếu nhiều
    pd.DataFrame(X).to_csv(folder / "secom.data", sep=" ", header=False, index=False, na_rep="NaN")
    times = pd.date_range("2008-01-01", periods=n, freq="3h")
    order = rng.permutation(n)         # file không xếp theo thời gian
    lines = [f'{1 if fail[i] else -1} "{times[order[i]]:%d/%m/%Y %H:%M:%S}"' for i in range(n)]
    (folder / "secom_labels.data").write_text("\n".join(lines), encoding="utf-8")
    return folder / "secom.data", folder / "secom_labels.data"


def test_time_split_and_planted_signal(tmp_path):
    X, y, time = load_secom(*make_files(tmp_path))
    assert time.is_monotonic_increasing and set(y) == {0, 1}
    result = train_and_evaluate(X, y, time, k=10)
    assert result.features.feature[0] == "f003"
    assert not {"f007", "f009"} & set(result.features.feature)
    assert result.metrics["test_pr_auc"] > 2 * result.metrics["test_fail_rate"]
    assert result.metrics["alarm_rate_test"] < 0.4
    assert result.metrics["test_pr_auc_low"] <= result.metrics["test_pr_auc"] <= result.metrics["test_pr_auc_high"]
    assert result.weekly.samples.sum() == result.metrics["test_samples"]


def test_single_csv_matches_two_file_format(tmp_path):
    X, y, time = load_secom(*make_files(tmp_path, n=100))
    frame = X.iloc[::-1].copy()
    frame.columns = range(frame.shape[1])
    frame.insert(0, "Time", time.iloc[::-1].astype(str))
    frame["Pass/Fail"] = np.where(y[::-1] == 1, 1, -1)
    frame.to_csv(tmp_path / "uci-secom.csv", index=False)
    X2, y2, time2 = load_secom_csv(tmp_path / "uci-secom.csv")
    pd.testing.assert_frame_equal(X2, X, check_dtype=False)
    assert (y2 == y).all() and (time2.to_numpy() == time.to_numpy()).all()
