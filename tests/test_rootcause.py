import numpy as np
import pytest

pytest.importorskip("shap")

from rag.rootcause.analysis import analyze
from rag.rootcause.demo import synthetic_process_data
from rag.rootcause.report import save_report


def test_planted_causes_rank_first(tmp_path):
    result = analyze(synthetic_process_data(), "defect", group="lot_id")
    assert set(result.ranking.feature[:2]) == {"etch_temperature_c", "etch_tool"}
    assert set(result.ranking.evidence[:2]) == {"mạnh"}
    by_name = result.ranking.set_index("feature")
    assert by_name.direction["etch_temperature_c"] == "giá trị cao → tăng nguy cơ"
    assert "ETCH-B" in by_name.direction["etch_tool"]
    assert "lot_id" not in by_name.index
    noise = ["chamber_pressure_mtorr", "gas_flow_sccm", "queue_time_h"]
    assert set(by_name.evidence[noise]) == {"yếu"}
    folder = save_report(result, tmp_path)
    assert all((folder / name).stat().st_size > 0 for name in ("ranking.csv", "report.md", "ranking.png"))


def test_random_target_is_not_trusted():
    data = synthetic_process_data()
    data["defect"] = np.random.default_rng(1).integers(0, 2, len(data))
    result = analyze(data, "defect", group="lot_id")
    assert set(result.ranking.evidence) == {"không đủ tin cậy"}
    assert "AUC" in result.warnings[0]


def test_multiclass_target_needs_positive_value():
    data = synthetic_process_data()
    data["defect"] = data["defect"].map({0: 6, 1: 4})
    with pytest.raises(ValueError, match="positive"):
        analyze(data, "defect")
    assert analyze(data, "defect", positive="4", group="lot_id").n_defect == int((data.defect == 4).sum())


def test_too_few_defects_is_rejected():
    data = synthetic_process_data()
    data["defect"] = 0
    data.loc[:3, "defect"] = 1
    with pytest.raises(ValueError, match="Cần ít nhất"):
        analyze(data, "defect")
