import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from rag.yieldpred.semiconductor import INSPECTION, load_semiconductor, train_and_evaluate


def _fake(path, effect):
    """30 lô giả; yield phụ thuộc node và (tuỳ effect) nhiệt độ."""
    rng = np.random.default_rng(0)
    rows = []
    for lot in range(30):
        node = ["10nm", "28nm"][lot % 2]
        for wafer in range(10):
            temperature = rng.normal(65, 2)
            value = (0.7 if node == "10nm" else 0.4) - effect * (temperature - 65) + rng.normal(0, 0.02)
            rows.append({
                "lot_id": f"LOT_{lot:02d}", "wafer_id": f"W{wafer:02d}", "product_type": "CPU",
                "technology_node": node, "process_date": str(pd.Timestamp("2023-01-01") + pd.Timedelta(days=lot))[:10],
                "etch_tool": "E1", "litho_tool": "L1", "deposition_tool": "D1", "implant_tool": "I1",
                "temperature": temperature, **{c: rng.random() for c in INSPECTION}, "yield": value,
            })
    pd.DataFrame(rows).sample(frac=1, random_state=1).to_csv(path, index=False)
    return load_semiconductor(path)


def test_finds_planted_effect(tmp_path):
    result = train_and_evaluate(_fake(tmp_path / "a.csv", effect=0.05))
    process = result.metrics["models"]["process"]
    assert process["gain_low"] > 0
    top = result.importance[result.importance.feature_set == "process"].feature.head(2)
    assert set(top) == {"technology_node", "temperature"}  # cả hai đều được cài vào yield
    assert not set(INSPECTION) & set(result.low_yield_table.columns)
    assert set(result.predictions.lot_id) == {f"LOT_{i:02d}" for i in range(24, 30)}


def test_no_signal_is_not_better_than_node_mean(tmp_path):
    result = train_and_evaluate(_fake(tmp_path / "b.csv", effect=0.0))
    assert result.metrics["models"]["process"]["gain_low"] <= 0
