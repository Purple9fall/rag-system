import json
from pathlib import Path

import pytest

<<<<<<< HEAD
from rag.lc.eda.constraints import FabConstraints, check_candidate
from rag.lc.eda.formulas import beat_length_um, effective_width_um, estimate_mmi, mmi_length_um
from rag.lc.eda.metrics import bandwidth_nm, metrics_from_spectra
from rag.lc.eda.proposer import clip_to_bounds, propose_next
from rag.lc.eda.simulators import MeepMMI2x2Simulator, SyntheticMMISimulator
from rag.lc.eda.spec import DesignSpec, evaluate_spec
=======
from rag.orchestration.eda.constraints import FabConstraints, check_candidate
from rag.orchestration.eda.formulas import beat_length_um, effective_width_um, estimate_mmi, mmi_length_um
from rag.orchestration.eda.metrics import bandwidth_nm, metrics_from_spectra
from rag.orchestration.eda.proposer import clip_to_bounds, propose_next
from rag.orchestration.eda.simulators import MeepMMI2x2Simulator, SyntheticMMISimulator
from rag.orchestration.eda.spec import DesignSpec, evaluate_spec
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2

PARAMS = {"mmi_length_um": 21.6, "mmi_width_um": 4.0, "wg_width_nm": 500.0, "input_offset_um": 0.7,
          "output_offset_um": 0.7, "wavelength_min_um": 1.5, "wavelength_max_um": 1.6, "num_wavelengths": 7,
          "core_index": 2.85, "cladding_index": 1.444, "resolution": 20}


def test_formulas_match_repo_meep_defaults():
    est = estimate_mmi(4.0, 2.85, 1.55, 1.444)  # paired
    assert est["effective_width_um"] == pytest.approx(4.2008, abs=1e-3)
    assert est["beat_length_um"] == pytest.approx(43.26, abs=0.05)
    assert est["mmi_length_um"] == pytest.approx(21.63, abs=0.05)  # repo mặc định 22 µm
    assert est["port_offset_um"] == pytest.approx(0.70, abs=0.005)  # repo mặc định 0.7 µm
    assert mmi_length_um(est["beat_length_um"], 2, "general") == pytest.approx(3 * est["mmi_length_um"], rel=1e-3)


def test_formulas_validate_inputs():
    with pytest.raises(ValueError):
        beat_length_um(-1, 2.8, 1.55)
    with pytest.raises(ValueError):
        mmi_length_um(40, 2, "symmetric")
    assert effective_width_um(4.0, 2.85) == 4.0  # không có cladding thì giữ nguyên


def test_metrics_match_real_meep_sample():
    # Số liệu thật từ data/processed/simulations/.../mmi_2x2_results.json (tại 1.54839 µm)
    wl = [1.5, 1.51579, 1.53191, 1.54839, 1.56522, 1.58242, 1.6]
    t31 = [0.43499, 0.33514, 0.29898, 0.28436, 0.32414, 0.29706, 0.23573]
    t41 = [0.35409, 0.17752, 0.15887, 0.17896, 0.17309, 0.1647, 0.09744]
    m = metrics_from_spectra(wl, t31, t41, center_um=1.55)
    assert m["center_wavelength_um"] == pytest.approx(1.54839)
    assert m["excess_loss_db"] == pytest.approx(3.3412, abs=1e-3)
    assert m["imbalance_db"] == pytest.approx(2.011, abs=1e-3)
    ev = evaluate_spec(m, DesignSpec())
    assert ev["passed"] is False and not ev["checks"][0]["ok"]
    with pytest.raises(ValueError):
        metrics_from_spectra([], [], [])


def test_bandwidth_longest_contiguous_run():
    wl = [1.50, 1.51, 1.52, 1.53, 1.54]
    el = [0.1, 0.1, 2.0, 0.1, 0.1]
    assert bandwidth_nm(wl, el, [0.1] * 5, 1.0, 1.0) == pytest.approx(10.0)


def test_constraints_flag_bad_ports():
    c = FabConstraints()
    assert check_candidate(PARAMS, c) == []
    bad = {**PARAMS, "input_offset_um": 0.05, "output_offset_um": 2.5, "wg_width_nm": 100}
    msgs = check_candidate(bad, c)
<<<<<<< HEAD
    assert len(msgs) >= 3
=======
    assert msgs
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2


def test_proposer_is_deterministic_and_bounded():
    bounds = {"mmi_length_um": [10, 30], "input_offset_um": [0.4, 1.0], "output_offset_um": [0.4, 1.0]}
    start = dict(PARAMS)
    assert propose_next([], start, bounds, 0) == start
    hist = [{"status": "ok", "objective": 2.0, "params": start}]
    a = propose_next(hist, start, bounds, 1, seed=3)
    assert a == propose_next(hist, start, bounds, 1, seed=3)
    assert 10 <= a["mmi_length_um"] <= 30 and a["output_offset_um"] == a["input_offset_um"]
    assert clip_to_bounds({"mmi_length_um": 99}, bounds)["mmi_length_um"] == 30


def test_synthetic_simulator_has_hidden_optimum_and_warns():
    sim = SyntheticMMISimulator()
    start = sim.simulate(PARAMS)
    best = sim.simulate({**PARAMS, "mmi_length_um": 21.6 * 0.85})
    assert start["status"] == best["status"] == "ok"
    assert best["metrics"]["excess_loss_db"] < start["metrics"]["excess_loss_db"]
    assert start["meta"]["synthetic"] is True
    assert sim.simulate({"mmi_length_um": 1})["status"] == "failed"


SAMPLE = {"solver_version": "meep-1.36.0", "spectra": {
<<<<<<< HEAD
    "wavelengths_um": [1.5, 1.55, 1.6], "T31": [0.4, 0.45, 0.3], "T41": [0.35, 0.40, 0.2]},
=======
    "wavelengths_um": [1.5, 1.55, 1.6], "T31": [0.4, 0.45, 0.3], "T41": [0.35, 0.40, 0.2], "T32": [0.35, 0.40, 0.2], "T42": [0.4, 0.45, 0.3]},
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2
    "solver_metadata": {"limitations": "2D"}}


def test_meep_adapter_reads_artifact(tmp_path):
    (tmp_path / "mmi_2x2_results.json").write_text(json.dumps(SAMPLE))
    seen = {}

    def runner(**kw):
        seen.update(kw)
        return {"status": "succeeded", "job_id": "j1", "local_artifacts": [str(tmp_path / "mmi_2x2_results.json")]}

    res = MeepMMI2x2Simulator(runner=runner).simulate(PARAMS)
    assert res["status"] == "ok" and res["metrics"]["center_wavelength_um"] == 1.55
<<<<<<< HEAD
    assert seen["mmi_length_um"] == 21.6 and seen["compute_transmission_matrix"] is False
=======
    assert seen["mmi_length_um"] == 21.6 and seen["compute_transmission_matrix"] is True
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2
    assert res["meta"]["warning"] == "2D"


@pytest.mark.parametrize("job", [
    {"status": "failed", "error": "boom"},
    {"status": "unavailable", "error": "server"},
    {"status": "succeeded", "local_artifacts": []},
])
def test_meep_adapter_failures_do_not_raise(job):
    assert MeepMMI2x2Simulator(runner=lambda **kw: job).simulate(PARAMS)["status"] == "failed"


def test_meep_adapter_survives_runner_exception():
    def runner(**kw):
        raise ConnectionError("tailscale down")

    res = MeepMMI2x2Simulator(runner=runner).simulate(PARAMS)
    assert res["status"] == "failed" and "tailscale" in res["error"]
