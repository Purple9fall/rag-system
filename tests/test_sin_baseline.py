"""SiN baseline contract, artifact scope, remote routing, and objective integration."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from rag.orchestration.eda.sin_baseline import SiNBaselineContract, SiNMMI3DSimulator
from rag.orchestration.eda.spec import evaluate_spec
from rag.integrations import meep_tools

PROFILE=Path(__file__).resolve().parents[2]/"lumerical-automation/configs/sin350_baseline.json"


def test_design_variables_free_and_assumed_technology_locked():
    contract=SiNBaselineContract.load(PROFILE)
    params=contract.candidate({"mmi_width_um":7.123,"mmi_length_um":71.567})
    assert params["mmi_width_um"]==7.123
    assert params["mmi_length_um"]==71.567
    assert params["box_thickness_um"]==6
    assert params["core_thickness_nm"]==350
    assert "core_index" not in params
    assert params["stage"]=="fdtd"
    for bad in ({"mmi_width_um":4,"mmi_length_um":40},
                {"mmi_width_um":6,"mmi_length_um":float("nan")},
                {"mmi_width_um":6,"mmi_length_um":40,"wg_width_um":2}):
        with pytest.raises(ValueError):contract.candidate(bad)
    spec=contract.evaluation_spec()
    assert spec["max_excess_loss_db"]==.5 and spec["max_imbalance_db"]==.2
    assert spec["min_bandwidth_nm"]==80
    assert spec["max_phase_error_deg"] is None
    assert spec["min_return_loss_db"] is None


def test_profile_cannot_hide_fixed_W_or_2d_index(tmp_path):
    data=json.loads(PROFILE.read_text())
    data["fixed_parameters"]["mmi_width_um"]=6
    path=tmp_path/"bad.json";path.write_text(json.dumps(data))
    with pytest.raises(ValueError):SiNBaselineContract.load(path)
    del data["fixed_parameters"]["mmi_width_um"]
    data["fixed_parameters"]["core_index"]=2.85
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):SiNBaselineContract.load(path)


def fake_artifacts(tmp_path, params, scope="nominal_full_stack_3d_frozen_material_unconverged"):
    count=params["num_wavelengths"]
    wls=[1.5+.1*i/(count-1) for i in range(count)]
    sp={"wavelengths_um":wls,**{k:[.49]*count for k in ("T31","T41","T32","T42")},
        "R11":[.001]*count,"R22":[.001]*count}
    coefficients={k:[{"real":.7 if k in ("S31","S42") else 0,
                      "imag":0 if k in ("S31","S42") else .7}]*count for k in ("S31","S41","S32","S42")}
    setup={"parameters":params,"validation_scope":scope,"materials":{"SiN":{"n":1.996}},"assumptions":{"test":"mock data"}}
    data={"spectra":sp,"transmission_matrix_2x2":{"spectra":coefficients},"reference_through":[[1.]*count]*2}
    files=[]
    for name,value in (("sin_mmi_setup.json",setup),("sin_mmi_fdtd.json",data)):
        path=tmp_path/name;path.write_text(json.dumps(value));files.append(str(path))
    return {"status":"succeeded","job_id":"mock-test","local_artifacts":files}


def test_adapter_six_metrics_and_objective_without_generic_2d(tmp_path):
    contract=SiNBaselineContract.load(PROFILE)
    params=contract.candidate(contract.profile["design_space"]["initial"])
    job=fake_artifacts(tmp_path,params)
    calls=[]
    def runner(**kwargs):calls.append(kwargs);return job
    simulator=SiNMMI3DSimulator(runner=runner)
    result=simulator.simulate(params)
    assert result["status"]=="ok"
    metrics=result["metrics"]
    for key in ("excess_loss_db","imbalance_db","insertion_loss_db","return_loss_db","phase_error_deg"):
        assert key in metrics
    evaluation=evaluate_spec(metrics,contract.evaluation_spec())
    assert evaluation["passed"]
    assert evaluation["bandwidth_nm"]==pytest.approx(100)
    assert evaluation["objective"]<1
    assert calls[0]["mmi_width_um"]==6 and "core_index" not in calls[0]
    assert not result["meta"]["ready_for_signoff"]


@pytest.mark.parametrize("scope",["geometry_objects_only","geometry_and_local_access_mode_only","3d_short_time_smoke_only"])
def test_adapter_rejects_non_propagation_artifacts(tmp_path,scope):
    contract=SiNBaselineContract.load(PROFILE)
    params=contract.candidate(contract.profile["design_space"]["initial"])
    job=fake_artifacts(tmp_path,params,scope)
    result=SiNMMI3DSimulator(runner=lambda **kwargs:job).simulate(params)
    assert result["status"]=="failed"
    assert result["metrics"] is None


def test_adapter_rejects_mismatched_parameters_and_unknown_remote_state(tmp_path):
    contract=SiNBaselineContract.load(PROFILE)
    params=contract.candidate(contract.profile["design_space"]["initial"])
    job=fake_artifacts(tmp_path,{**params,"mmi_length_um":99})
    assert SiNMMI3DSimulator(runner=lambda **kwargs:job).simulate(params)["status"]=="failed"
    def timeout(**kwargs):raise TimeoutError("test timeout")
    result=SiNMMI3DSimulator(runner=timeout).simulate(params)
    assert result["meta"]["stop_retry"]


def test_remote_tool_selects_new_workflow_with_no_2d_fallback(monkeypatch):
    calls=[]
    class Client:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def health(self):return {"meep_ready":True}
        def run_workflow(self,name,params,**kwargs):calls.append((name,params));return {"status":"failed","error":"intentional test"}
    monkeypatch.setattr(meep_tools,"build_eda_client",lambda settings:Client())
    settings=SimpleNamespace(eda_job_poll_interval=.1,eda_job_wait_timeout=1)
    job=meep_tools.run_meep_sin_mmi_3d(6,40,settings=settings,download_artifacts=False)
    assert job["status"]=="failed"
    assert calls==[("meep_sin_mmi_3d",{"mmi_width_um":6,"mmi_length_um":40,"stage":"fdtd"})]


def test_bounded_campaign_exposes_only_W_L_and_never_claims_signoff(monkeypatch,tmp_path):
    import copy
    from dataclasses import make_dataclass
    import importlib.util
    import sys
    import rag.config
    from rag.orchestration.eda import optimizer
    path=Path(__file__).resolve().parents[1]/"scripts/sin_design.py"
    module_spec=importlib.util.spec_from_file_location("sin_design_test_cli",path)
    module=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(module)
    contract=SiNBaselineContract.load(PROFILE)
    params=contract.candidate(contract.profile["design_space"]["initial"])
    job=fake_artifacts(tmp_path,params)
    good=SiNMMI3DSimulator(runner=lambda **kw:job).simulate(params)
    calls=[]
    class Simulator:
        def __init__(self,settings):assert settings.eda_job_wait_timeout==21600
        def simulate(self,params):
            calls.append(params)
            result=copy.deepcopy(good)
            if len(calls)==1:result["metrics"]["spectrum"]["excess_loss_db"]=[1.]*params["num_wavelengths"]
            return result
    settings_type=make_dataclass("TestSettings",[("eda_job_wait_timeout",float)],frozen=True)
    monkeypatch.setattr(rag.config,"load_settings",lambda:settings_type(1.))
    monkeypatch.setattr(module,"SiNMMI3DSimulator",Simulator)
    def propose(history,start,bounds,iteration,config):
        assert set(bounds)=={"mmi_width_um","mmi_length_um"}
        return {**start,"mmi_width_um":6+.1*iteration},{"phase":"test_stub"}
    monkeypatch.setattr(optimizer,"propose",propose)
    output=tmp_path/"campaign"
    monkeypatch.setattr(sys,"argv",[str(path),"--mode","bayes","--max-iter","2","--output",str(output)])
    assert module.main()==0
    history=json.loads((output/"history.json").read_text())
    assert len(calls)==2
    assert calls[0]["mmi_width_um"]!=calls[1]["mmi_width_um"]
    assert calls[0]["wg_width_um"]==calls[1]["wg_width_um"]==1
    assert history["solver_calls"]==2
    assert history["status"]=="nominal_feasible_unverified"
    assert not history["ready_for_signoff"]
    assert history["llm_calls"]==0
