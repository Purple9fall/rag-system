import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from rag.yieldpred.awfd import detect, load_awfd, summarize


def _write(path, abnormal_lots):
    """Tập học (lô < 140) toàn bình thường; lô bất thường có f1 ở bước 4 cao hơn."""
    rng = np.random.default_rng(0)
    rows = []
    for lot in range(200):
        abnormal = int(lot in abnormal_lots)
        for step in [2, 4] + ([-1] if lot % 3 == 0 else []):
            for t in np.linspace(0, 1, 6):
                rows.append({"MaterialID": lot, "StepID": step, "duration_ms": t, "Target": abnormal,
                             "is_test": int(lot >= 140),
                             "f1": rng.normal(5.0 * abnormal * (step == 4), 1), "f2": rng.normal()})
    pd.DataFrame(rows).sample(frac=1, random_state=1).to_csv(path, index=False)
    return summarize(load_awfd(path))


def test_finds_planted_fault_without_abnormal_training_lots(tmp_path):
    result = detect(*_write(tmp_path / "d.csv", set(range(140, 200, 2))))

    m = result.metrics
    assert m["train_lots"] == 140 and m["test_abnormal"] == 30
    assert m["test_roc_auc"] > 0.95 and m["tp"] >= 27 and m["fp"] <= 8
    assert result.features.feature.iloc[0].startswith("f1_step4_")
    assert not any("step-1" in f for f in result.features.feature)


def test_reports_ranks_when_very_few_abnormal(tmp_path):
    result = detect(*_write(tmp_path / "d.csv", {150, 170}))

    ranks = result.metrics["abnormal_ranks"]
    assert len(ranks) == 2 and max(ranks) <= 5


def test_rejects_lot_in_both_splits():
    frame = pd.DataFrame({"materialid": [1, 1], "stepid": [2, 2], "duration_ms": [0, 1],
                          "target": [0, 0], "is_test": [0, 1], "f1": [0.1, 0.2]})
    with pytest.raises(ValueError, match="is_test"):
        summarize(frame)
