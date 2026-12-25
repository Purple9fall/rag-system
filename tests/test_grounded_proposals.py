import json
from types import SimpleNamespace
import pytest
from langchain_core.documents import Document
from rag.orchestration.requirements import RequirementsIntake, EXAMPLE_SPEC


TEXT='MMI 2x2 50:50 at 1550 nm has excess loss 0.4 dB. Effective core index 2.85, cladding 1.444, MMI width 4 um.'

def fact(field,value,unit,quote):return dict(field=field,value=value,unit=unit,quote=quote)
CONDITIONS=[fact('device_type','mmi_2x2','','MMI 2x2'),fact('split_ratio','50:50','','50:50'),
            fact('center_wavelength_um','1550','nm','1550 nm')]


def proposal(**extra):
    return dict(field='max_excess_loss_db',value='0.4',unit='dB',quote='excess loss 0.4 dB',ref='R1',rationale='Recommended target from matching 50:50 MMI; requires simulation verification',conditions=CONDITIONS,**extra)


class Model:
    def __init__(self,p):self.payload=p;self.calls=0
    def invoke(self,prompt):self.calls+=1;return SimpleNamespace(content=json.dumps(self.payload))


class Retriever:
    def __init__(self,scope='full_text',text=TEXT):self.calls=[];self.scope=scope;self.text=text
    def invoke(self,query):
        self.calls.append(query)
        return [Document(page_content=self.text,metadata={'file_name':'paper.pdf','chunk_index':3,'content_scope':self.scope,'chunk_id':'c1'})]


def intake(p=None,scope='full_text'):
    retriever=Retriever(scope)
    model=Model({'proposals':[p or proposal()],'notes':[]})
    state=RequirementsIntake(model,proposal_retriever=retriever)
    state.values={k:EXAMPLE_SPEC[k] for k in ('device_type','split_ratio','center_wavelength_um')}
    state.sources={k:{'kind':'user','quote':'test fixture'} for k in state.values}
    return state,model,retriever


def test_rag_proposal_has_source_is_pending_then_accepts_without_overwriting():
    s,m,r=intake();s.submit('dùng đề xuất')
    assert len(r.calls)==2 and m.calls==1
    assert 'max_excess_loss_db' not in s.values
    assert 'paper.pdf' in s.review() and 'chấp nhận đề xuất' in s.review()
    s.submit('chấp nhận đề xuất')
    assert s.values['max_excess_loss_db']==.4 and s.values['center_wavelength_um']==1.55
    assert s.sources['max_excess_loss_db']['kind']=='accepted_rag_proposal'
    assert s.sources['max_excess_loss_db']['chunk_id']=='c1'
    with pytest.raises(ValueError):s.confirm()


@pytest.mark.parametrize('scope',['abstract_only','unknown'])
def test_abstract_and_unknown_do_not_justify_numbers(scope):
    s,m,r=intake(scope=scope);s.submit('đề xuất')
    assert not s.pending_proposals['proposals'] and m.calls==0
    with pytest.raises(ValueError):s.submit('chấp nhận đề xuất')


@pytest.mark.parametrize('change',[{'quote':'excess loss 0.1 dB','value':'0.1'}, {'ref':'fake'},
 {'conditions':CONDITIONS[:-1]}, {'conditions':CONDITIONS[:-1]+[fact('center_wavelength_um','1500','nm','1500 nm')]}])
def test_fabricated_or_mismatched_evidence_rejected(change):
    p=proposal();p.update(change);s,m,r=intake(p);s.submit('đề xuất')
    assert not s.pending_proposals['proposals'] and s.pending_proposals['rejected']


def test_no_rag_is_not_static_fallback():
    s=RequirementsIntake(None);s.values={k:EXAMPLE_SPEC[k] for k in ('device_type','split_ratio','center_wavelength_um')}
    s.submit('dùng đề xuất')
    assert set(s.values)=={'device_type','split_ratio','center_wavelength_um'}
    assert not s.pending_proposals['proposals']


def test_stale_suggestion_requires_retrieval_again():
    s,m,r=intake();s.submit('đề xuất');s.values['center_wavelength_um']=1.3
    with pytest.raises(ValueError,match='thay đổi'):s.submit('chấp nhận đề xuất')


def test_existing_user_metric_not_replaced():
    s,m,r=intake();s.values['max_excess_loss_db']=.2;s.submit('đề xuất')
    assert not s.pending_proposals['proposals'] and s.values['max_excess_loss_db']==.2


def test_geometry_needs_known_matching_indices():
    p=proposal();p.update(field='mmi_width_um',value='4',unit='um',quote='MMI width 4 um')
    s,m,r=intake(p);s.submit('đề xuất')
    assert not s.pending_proposals['proposals']


def test_rag_failure_no_inferred_values():
    s,m,r=intake()
    def down(_):raise RuntimeError('DB unavailable')
    r.invoke=down;s.submit('đề xuất')
    assert not s.pending_proposals['proposals'] and 'DB unavailable' in s.review()


def test_accepted_rag_proposal_persisted_in_receipt_and_run(tmp_path):
    from rag.orchestration.session import DesignSession
    from rag.orchestration.retriever import NullRetriever
    from rag.orchestration.eda.simulators import SyntheticMMISimulator
    from rag.orchestration.eda.optimizer import OptimizerConfig
    s,m,r=intake()
    s.values={k:v for k,v in EXAMPLE_SPEC.items() if k!='max_excess_loss_db'}
    s.sources={k:{'kind':'user','quote':'explicit fixture'} for k in s.values}
    s.submit('đề xuất');s.submit('chấp nhận đề xuất');spec,receipt=s.confirm()
    session=DesignSession(spec,requirements=receipt,retriever=NullRetriever(),simulator=SyntheticMMISimulator(),
        optimizer=OptimizerConfig(method='random'),max_iterations=1,root=tmp_path)
    session.advance();history=json.loads((session.folder/'history.json').read_text())
    assert history['requirements']['sources']['max_excess_loss_db']['ref']=='R1'
    assert history['requirements']['proposal_history'][0]['evidence'][0]['file_name']=='paper.pdf'
    assert history['spec']['max_excess_loss_db']==.4


def test_factory_loaded_only_on_proposal_and_cached():
    s,m,r=intake();s.proposal_retriever=None
    calls=[]
    def factory():calls.append(True);return r
    s.proposal_retriever_factory=factory
    assert calls==[]
    s.submit('đề xuất');s.submit('đề xuất')
    assert calls==[True]


def test_accept_without_proposal_does_not_poison_valid_cli_draft():
    from rag.orchestration.requirements import collect_cli
    answers=iter(['chấp nhận đề xuất','xác nhận'])
    spec,receipt=collect_cli(None,'dùng mẫu thử',read=lambda _:next(answers),write=lambda _:None)
    assert receipt['confirmed'] and spec.max_excess_loss_db==1.


def test_missing_center_can_be_assumed_explicitly_without_rag_claim():
    s=RequirementsIntake(None)
    s.values={'device_type':'mmi_2x2','split_ratio':'50:50'}
    s.sources={k:{'kind':'user','quote':'MMI 2x2 50:50'} for k in s.values}
    s.submit('đề xuất')
    assert 'center_wavelength_um' not in s.values
    assert not s.pending_proposals['proposals']
    assert s.pending_proposals['assumptions']['center_wavelength_um']['source']['ref'] is None
    assert 'GIẢ ĐỊNH' in s.review()
    with pytest.raises(ValueError):s.confirm()
    s.submit('chấp nhận giả định')
    spec,receipt=s.confirm()
    assert spec.center_wavelength_um==1.55
    assert receipt['sources']['core_index']['kind']=='accepted_engineering_assumption'
    assert receipt['proposal_history'][0]['assumptions']  # original review preserved


def test_rag_and_assumptions_require_separate_acceptance_and_preserve_user_values():
    s,m,r=intake();s.values['max_phase_error_deg']=2.
    s.submit('đề xuất')
    s.submit('chấp nhận giả định')
    assert s.values['max_phase_error_deg']==2. and 'max_excess_loss_db' not in s.values
    with pytest.raises(ValueError):s.confirm()
    s.submit('chấp nhận đề xuất');spec,receipt=s.confirm()
    assert spec.max_excess_loss_db==.4 and spec.max_phase_error_deg==2.
    assert receipt['sources']['max_excess_loss_db']['kind']=='accepted_rag_proposal'
    assert receipt['sources']['core_index']['kind']=='accepted_engineering_assumption'


def test_assumption_cannot_fill_identity_or_clear_extraction_error():
    s=RequirementsIntake(None);s.submit('đề xuất')
    assert not s.pending_proposals['assumptions']
    with pytest.raises(ValueError):s.submit('chấp nhận giả định')
    s.values={'device_type':'mmi_2x2','split_ratio':'50:50'};s.errors=['conflicting EL']
    s.submit('đề xuất');s.submit('chấp nhận giả định')
    with pytest.raises(ValueError):s.confirm()


def test_assumed_band_respects_user_bandwidth():
    s=RequirementsIntake(None);s.values={'device_type':'mmi_2x2','split_ratio':'50:50','min_bandwidth_nm':200.}
    s.submit('đề xuất');assert s.pending_proposals['assumptions']['wavelength_span_um']['value']==.2
    s.submit('chấp nhận giả định');spec,_=s.confirm()
    assert spec.min_bandwidth_nm==200.
