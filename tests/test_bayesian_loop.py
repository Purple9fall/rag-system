import json
import math

import pytest

from rag.orchestration.eda.optimizer import OptimizerConfig, TUNABLE, propose
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.eda.spec import DesignSpec, evaluate_spec
from rag.orchestration.retriever import NullRetriever
from rag.orchestration.session import DesignSession


def test_band_objective_cannot_pass_from_center_only():
    metrics = {"excess_loss_db": .2, "imbalance_db": .3,
               "excess_loss_db_worst": 2., "imbalance_db_worst": .4}
    assert evaluate_spec(metrics, DesignSpec())["passed"]
    result = evaluate_spec(metrics, DesignSpec(metric_scope="band"))
    assert not result["passed"] and result["objective"] == 2


def test_bandwidth_and_zero_threshold_affect_objective():
    metrics = {"excess_loss_db": 0., "imbalance_db": 0.,
               "spectrum": {"wavelengths_um": [1.5, 1.55, 1.6],
                            "excess_loss_db": [2., 0., 2.], "imbalance_db": [0., 0., 0.]}}
    result = evaluate_spec(metrics, DesignSpec(max_excess_loss_db=0, min_bandwidth_nm=50))
    assert not result["passed"] and result["objective"] > 1
    metrics["excess_loss_db"] = .1
    assert math.isfinite(evaluate_spec(metrics, DesignSpec(max_excess_loss_db=0))["objective"])


def test_bayes_uses_only_valid_unique_observations_and_is_reproducible():
    start = dict(zip(TUNABLE, [15., .6, .6]))
    bounds = dict(zip(TUNABLE, [(10., 20.), (.3, .9), (.3, .9)]))
    rows = [{"status": "ok", "objective": 2., "params": start},
            {"status": "ok", "objective": 1., "params": {**start, "mmi_length_um": 17.}}]
    rows += [rows[0], {"status": "failed", "objective": -999., "params": {**start, "mmi_length_um": 18.}},
             {"status": "ok", "objective": float("nan"), "params": {**start, "mmi_length_um": 19.}}]
    cfg = OptimizerConfig(initial_points=2, seed=7)
    a, meta = propose(rows, start, bounds, 5, cfg)
    b, _ = propose(rows, start, bounds, 5, cfg)
    assert a == pytest.approx(b)
    assert meta["phase"] == "bayes" and meta["training_points"] == 2
    assert all(bounds[k][0] <= a[k] <= bounds[k][1] for k in TUNABLE)
    assert a not in [r["params"] for r in rows]


def test_campaign_reaches_acquisition_and_saves_each_trial(tmp_path):
    class AuditedSimulator(SyntheticMMISimulator):
        def simulate(self, params):
            saved = json.loads(next(tmp_path.glob("*/history.json")).read_text())
            assert saved["status"] == "simulation_pending"
            assert saved["candidate"] == params
            return super().simulate(params)

    session = DesignSession(DesignSpec(max_excess_loss_db=.01, max_imbalance_db=.01, metric_scope="band"),
                            retriever=NullRetriever(), simulator=AuditedSimulator(), max_iterations=4,
                            optimizer=OptimizerConfig(initial_points=2), root=tmp_path)
    state = session.advance()
    assert state["status"] == "exhausted" and len(state["history"]) == 4
    assert state["history"][2]["proposal"]["phase"] == "bayes"
    assert len({tuple(h["params"][k] for k in TUNABLE) for h in state["history"]}) == 4
    saved = json.loads((session.folder / "history.json").read_text())
    assert saved["optimizer"] == OptimizerConfig(initial_points=2).to_dict()
    assert saved["run_metadata"]["simulator"] == "synthetic"
    assert saved["status"] == "exhausted"


def test_optimizer_error_stops_before_solver(monkeypatch, tmp_path):
    def broken(*args, **kwargs):
        raise RuntimeError("GP failed")
    monkeypatch.setattr("rag.orchestration.design_graph.propose_candidate", broken)
    session = DesignSession(DesignSpec(), retriever=NullRetriever(), simulator=SyntheticMMISimulator(), root=tmp_path)
    state = session.advance()
    assert state["status"] == "optimizer_error" and not state["history"]
    assert "GP failed" in state["report"]


def test_invalid_metrics_never_become_gp_observations(tmp_path):
    class Invalid(SyntheticMMISimulator):
        def simulate(self, params):
            result = super().simulate(params)
            result["metrics"]["excess_loss_db"] = float("nan")
            return result
    state = DesignSession(DesignSpec(), retriever=NullRetriever(), simulator=Invalid(), root=tmp_path).advance()
    assert state["status"] == "simulator_error"
    assert all(h["objective"] is None for h in state["history"])
