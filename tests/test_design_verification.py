from copy import deepcopy
import json
import pytest
from rag.orchestration.design_verification import plan, assess
from rag.orchestration.eda.metrics import metrics_from_mmi_spectra
from rag.orchestration.eda.spec import DesignSpec


def records(tmp_path):
    sp = dict(wavelengths_um=[1.5,1.55,1.6], **{k:[.48]*3 for k in ('T31','T41','T32','T42')})
    metrics = metrics_from_mmi_spectra(sp, center_um=1.55)
    rows=[]
    for p in plan({'resolution':20,'pml_um':1.,'mmi_length_um':21.}):
        folder=tmp_path/p['name'];folder.mkdir(exist_ok=True)
        artifact=folder/'mmi_2x2_results.json'
        artifact.write_text(json.dumps(dict(solver='meep_fdtd',solver_version='meep-1.36',parameters=p['params'],spectra=sp)))
        rows.append({**p, 'result':dict(status='ok',metrics=deepcopy(metrics),meta={'solver_version':'meep-1.36','local_artifacts':[str(artifact)]})})
    return rows


def test_protocol_keeps_geometry():
    p=plan({'resolution':20,'pml_um':1.,'mmi_length_um':21.})
    assert [x['params']['mmi_length_um'] for x in p]==[21]*3
    assert p[1]['params']['resolution']==40
    assert p[2]['params']['pml_um']==1.5
    with pytest.raises(ValueError): plan({'resolution':60})


def test_real_success_and_synthetic_not_verified(tmp_path):
    rows=records(tmp_path)
    assert assess(rows,DesignSpec())['verified']
    rows[0]['result']['meta']['synthetic']=True
    assert not assess(rows,DesignSpec())['verified']


def test_missing_and_changed_geometry_fail(tmp_path):
    rows=records(tmp_path)
    assert not assess(rows[:2],DesignSpec())['verified']
    rows[1]['params']['mmi_length_um']=22
    assert not assess(rows,DesignSpec())['verified']


def test_good_objective_but_unconverged_fails(tmp_path):
    rows=records(tmp_path)
    rows[1]['result']['metrics']['spectrum']['excess_loss_db'][0]+=.2
    result=assess(rows,DesignSpec())
    assert not result['verified']
    assert result['deltas']['fine']['excess_loss_db']==pytest.approx(.2)


def test_no_spectrum_or_modal_artifact_cannot_pass(tmp_path):
    rows=records(tmp_path)
    assert not assess(rows,DesignSpec(),power_scope='modal')['verified']
    del rows[1]['result']['metrics']['spectrum']
    assert not assess(rows,DesignSpec())['verified']


def test_replayed_artifact_cannot_verify(tmp_path):
    rows=records(tmp_path)
    rows[1]['result']['meta']['local_artifacts']=rows[0]['result']['meta']['local_artifacts']
    result=assess(rows,DesignSpec())
    assert not result['verified']
    assert 'parameter mismatch: resolution' in result['reasons'][0]


def test_wrong_geometry_artifact_cannot_verify(tmp_path):
    rows=records(tmp_path)
    path=tmp_path/'base'/'mmi_2x2_results.json'
    raw=json.loads(path.read_text());raw['parameters']['mmi_length_um']=22
    path.write_text(json.dumps(raw))
    assert not assess(rows,DesignSpec())['verified']


@pytest.mark.parametrize('tolerance',[0,-1,float('nan'),float('inf')])
def test_bad_tolerance(tolerance):
    with pytest.raises(ValueError): assess([],DesignSpec(),tolerance_db=tolerance)
