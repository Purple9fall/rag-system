import math
import pytest
from rag.orchestration.eda.extended_metrics import extended_metrics
from rag.orchestration.eda.spec import DesignSpec,evaluate_spec
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.retriever import NullRetriever
from rag.orchestration.session import DesignSession
from rag.orchestration.eda.optimizer import OptimizerConfig


def fixture():
    sp={'wavelengths_um':[1.5,1.525,1.55,1.575,1.6],**{k:[.5]*5 for k in ['T31','T41','T32','T42']},
        'R11':[.001]*5,'R22':[.001]*5}
    coeff={k:[1/math.sqrt(2)*(1j if k in ('S41','S32') else 1)]*5 for k in ['S31','S41','S32','S42']}
    return sp,coeff


def spec():return DesignSpec(max_insertion_loss_db=4.6,max_phase_error_deg=5,min_return_loss_db=20,min_bandwidth_nm=50)


def test_ideal_all_six_metrics():
    sp,c=fixture();m=extended_metrics(sp,center_um=1.55,coefficients=c)
    assert m['insertion_loss_db']==pytest.approx(3.0103,abs=1e-4)
    assert m['return_loss_db']==pytest.approx(30)
    assert m['phase_error_deg']==0
    e=evaluate_spec(m,spec())
    assert e['passed'] and e['bandwidth_nm']==pytest.approx(100)
    assert len(e['checks'])==6


@pytest.mark.parametrize('metric,value',[('phase_error_deg',8),('return_loss_db',10),('insertion_loss_db',6),('imbalance_db',2),('excess_loss_db',2)])
def test_each_requirement_can_fail_bo(metric,value):
    sp,c=fixture();m=extended_metrics(sp,center_um=1.55,coefficients=c)
    m['spectrum'][metric]=[value]*5
    e=evaluate_spec(m,spec());assert not e['passed'] and e['objective']>1


def test_band_must_contain_center_and_not_use_detached_good_region():
    sp,c=fixture();m=extended_metrics(sp,center_um=1.55,coefficients=c)
    m['spectrum']['phase_error_deg'][2]=10
    e=evaluate_spec(m,spec());assert e['bandwidth_nm']==0 and not e['passed']


def test_missing_reflection_is_error_not_zero():
    sp,c=fixture();del sp['R11']
    m=extended_metrics(sp,center_um=1.55,coefficients=c)
    with pytest.raises(KeyError):evaluate_spec(m,spec())


def test_full_loop_reaches_gp_and_keeps_spectra(tmp_path):
    session=DesignSession(spec(),retriever=NullRetriever(),simulator=SyntheticMMISimulator(),max_iterations=4,
                          optimizer=OptimizerConfig(initial_points=2),root=tmp_path,stop_on_pass=False)
    s=session.advance()
    assert len(s['history'])==4 and s['history'][2]['proposal']['phase']=='bayes'
    assert all(len(h['evaluation']['checks'])==6 and 'phase_error_deg' in h['metrics']['spectrum'] for h in s['history'])
