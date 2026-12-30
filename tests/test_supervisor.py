"""Real LangChain tool dispatch with fake role models/solver; no paid or FDTD calls."""
from pathlib import Path
import json

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from rag.orchestration.eda.extended_metrics import extended_metrics
from rag.orchestration.eda.sin_baseline import SiNBaselineContract
from rag.orchestration.supervisor import SupervisorBudget, SupervisorSession
from rag.orchestration.supervisor_contract import RequirementBatch, apply_requirements

PROFILE=Path(__file__).resolve().parents[2]/'lumerical-automation/configs/sin350_baseline.json'


class ToolModel(FakeMessagesListChatModel):
    def bind_tools(self,tools,**kwargs):return self


def answer(text='',name=None,args=None,identifier='t'):
    return AIMessage(content=text,tool_calls=([{'name':name,'args':args or {},'id':identifier,'type':'tool_call'}] if name else []),
                     usage_metadata={'input_tokens':20,'output_tokens':5,'total_tokens':25})


class FakeSimulator:
    name='test_fixture_not_physics'
    def __init__(self,unknown=False):self.calls=[];self.unknown=unknown
    def simulate(self,params):
        self.calls.append(params)
        if self.unknown:return {'status':'failed','metrics':None,'error':'test connection lost','meta':{'stop_retry':True}}
        n=params['num_wavelengths'];lo=params['wavelength_min_um'];hi=params['wavelength_max_um']
        sp={'wavelengths_um':[lo+(hi-lo)*i/(n-1) for i in range(n)],
            **{k:[.49]*n for k in ('T31','T41','T32','T42')},'R11':[.001]*n,'R22':[.001]*n}
        coeff={k:[.7j if k in ('S41','S32') else .7]*n for k in ('S31','S41','S32','S42')}
        metrics=extended_metrics(sp,center_um=1.55,coefficients=coeff)
        return {'status':'ok','metrics':metrics,'error':None,
                'meta':{'synthetic':True,'warning':'software test fixture, not a physical result'}}


def make_session(tmp_path,supervisor,design,review=None,*,budget=None,simulator=None,request='',req=None):
    models={role:ToolModel(responses=responses) for role,responses in {
        'supervisor':supervisor,'design':design,'review':review or [answer('Review complete.')],
        'requirements':req or [answer('{"facts":[],"unsupported":[],"questions":[]}')],
        'research':[answer('No evidence in fixture.')]}.items()}
    return SupervisorSession(SiNBaselineContract.load(PROFILE),models=models,
                             simulator=simulator or FakeSimulator(),folder=tmp_path/'run',request=request,
                             use_profile_targets=not request,budget=budget or SupervisorBudget(solver_calls=4,verification_reserve=0,model_calls=30))


def test_supervisor_delegates_multi_experiment_then_independent_review(monkeypatch,tmp_path):
    import rag.orchestration.supervisor as module
    proposals=[]
    def proposal(history,start,bounds,iteration,config):
        proposals.append(iteration)
        return {'mmi_width_um':5.5+iteration*.1,'mmi_length_um':30.}, {'phase':'test_fixture'}
    monkeypatch.setattr(module,'propose',proposal)
    session=make_session(tmp_path,
        [answer(name='design_agent',args={'task':'Test two W/L candidates','solver_calls':2},identifier='s1'),
         answer(name='review_agent',args={'task':'Independently review measured trials','solver_calls':0},identifier='s2'),
         answer(name='finish_campaign',args={'summary':'Measured nominal results only.'},identifier='s3')],
        [answer(name='run_bo_batch',args={'steps':2},identifier='d1'),answer('<think>INTERNAL_DO_NOT_SAVE</think>Two measured trials: 0 and 1.')],
        [answer(name='inspect_trial',args={'trial_id':0},identifier='r1'),answer('Nominal measurements do not prove convergence.')])
    state=session.run()
    assert len(session.simulator.calls)==2
    assert proposals==[0,1]
    assert [d['role'] for d in state['delegations']]==['design','review']
    assert state['delegations'][0]['solver_calls_used']==2
    assert state['status']=='nominal_feasible_unverified'
    assert state['token_usage']['supervisor']['calls']==3
    assert state['token_usage']['design']['calls']==2
    assert state['token_usage']['review']['calls']==2
    assert state['llm_attempts']==7
    assert not state['ready_for_signoff']
    saved=(session.folder/'history.json').read_text()
    assert 'INTERNAL_DO_NOT_SAVE' not in saved
    assert 'reasoning_content' not in saved


def test_reserved_budget_and_five_review_checks(monkeypatch,tmp_path):
    import rag.orchestration.supervisor as module
    monkeypatch.setattr(module,'propose',lambda *args,**kwargs:({'mmi_width_um':5.5,'mmi_length_um':30.},{'phase':'test_fixture'}))
    session=make_session(tmp_path,
        [answer(name='design_agent',args={'task':'Explore with one job available','solver_calls':2},identifier='s1'),
         answer(name='review_agent',args={'task':'Verify trial 0 with five checks','solver_calls':5},identifier='s2'),
         answer(name='finish_campaign',args={'summary':'Numerical checks only.'},identifier='s3')],
        [answer(name='run_bo_batch',args={'steps':2},identifier='d1'),answer('One trial; reserve preserved.')],
        [answer(name='verify_trial',args={'trial_id':0},identifier='r1'),answer('Five numerical checks completed.')],
        budget=SupervisorBudget(solver_calls=6,verification_reserve=5,model_calls=30))
    state=session.run()
    assert state['solver_calls']==6
    assert sum(r['kind']=='exploration' for r in state['history'])==1
    assert len(state['verification'])==1
    assert state['verification'][0]['numerical_checks_passed']
    assert not state['verification'][0]['ready_for_signoff']
    assert all(p['mmi_width_um']==5.5 and p['mmi_length_um']==30 for p in session.simulator.calls)
    assert all(p['core_thickness_nm']==350 and p['box_thickness_um']==6 for p in session.simulator.calls)


def test_unknown_job_stops_worker_without_resubmission(tmp_path):
    sim=FakeSimulator(unknown=True)
    session=make_session(tmp_path,[answer(name='design_agent',args={'task':'Evaluate','solver_calls':2})],
                         [answer(name='evaluate_candidate',args={'mmi_width_um':6,'mmi_length_um':40,'hypothesis':'test'})],simulator=sim)
    state=session.run()
    assert state['status']=='solver_state_unknown'
    assert len(sim.calls)==1
    assert state['solver_calls']==1
    assert state['history'][0]['status']=='failed'


def test_resource_rejection_does_not_consume_or_submit_job(tmp_path):
    session=make_session(tmp_path,[answer(name='finish_campaign',args={'summary':'No jobs.'})],
                        [answer(name='evaluate_candidate',args={'mmi_width_um':10,'mmi_length_um':200,'hypothesis':'resource test'}),answer('Too large.')])
    result=session.delegate('design','Test resource estimate',1)
    assert session.state['history'][0]['status']=='resource_rejected'
    assert session.state['solver_calls']==0
    assert session.simulator.calls==[]


def test_delegate_cannot_exceed_allowance_or_change_materials(tmp_path):
    session=make_session(tmp_path,[answer('done')],
                        [answer(name='run_bo_batch',args={'steps':3}),answer('No experiment executed.')])
    session.delegate('design','Only one allowed',1)
    assert session.state['solver_calls']==0
    session.scope={'role':'design','remaining':1}
    params=session.contract.candidate({'mmi_width_um':6,'mmi_length_um':40})
    with pytest.raises(ValueError,match='fixed profile'):session.run_solver({**params,'core_thickness_nm':220})
    session.scope={'role':'review','remaining':1}
    with pytest.raises(ValueError,match='role'):session.run_solver(params)
    assert session.simulator.calls==[]


def test_requirements_use_exact_quotes_then_freeze(tmp_path):
    request='Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.3 dB.'
    data={'facts':[{'field':'max_excess_loss_db','value':'0.3','unit':'dB','quote':'EL tối đa 0.3 dB'}], 'questions':[], 'unsupported':[]}
    session=make_session(tmp_path,[answer('done')],[answer('done')],request=request,req=[answer(json.dumps(data))])
    result=session.delegate('requirements','Normalize user CTKT')
    assert session.state['requirements_ready']
    assert session.contract.evaluation_spec()['max_excess_loss_db']==.3
    assert session.contract.evaluation_spec()['max_imbalance_db']==.2
    assert result['sources']['max_excess_loss_db']['kind']=='user'
    assert 'core_index' not in session.contract.profile['fixed_parameters']


def test_incompatible_requirements_block_before_solver(tmp_path):
    request='MMI 2x2 tại 1310 nm'
    data={'facts':[{'field':'center_wavelength_um','value':'1310','unit':'nm','quote':'tại 1310 nm'}]}
    session=make_session(tmp_path,[answer('done')],[answer('done')],request=request,req=[answer(json.dumps(data))])
    result=session.delegate('requirements','Normalize')
    assert result['status']=='requirements_blocked'
    assert not session.state['requirements_ready']
    assert session.simulator.calls==[]


def test_no_rag_never_fabricates_evidence(tmp_path):
    session=make_session(tmp_path,[answer('done')],[answer('done')])
    result=session.delegate('research','Find SiN evidence',queries=['SiN 350 nm MMI'])
    assert result['status']=='retrieval_unavailable'
    assert session.models['research'].usage['calls']==0
    assert session.state['evidence']==[]


def test_model_call_budget_stops_loop(tmp_path):
    session=make_session(tmp_path,[answer(name='campaign_status')],[answer('done')],
                         budget=SupervisorBudget(solver_calls=1,verification_reserve=0,model_calls=2,supervisor_calls=10))
    state=session.run()
    assert state['status']=='model_budget_exhausted'
    assert state['llm_attempts']==2
    assert state['solver_calls']==0


def test_unquoted_threshold_cannot_be_applied():
    contract=SiNBaselineContract.load(PROFILE)
    batch=RequirementBatch.model_validate({'facts':[{'field':'max_excess_loss_db','value':'0.1','unit':'dB','quote':'EL 0.1 dB'}]})
    with pytest.raises(ValueError,match='Trích dẫn'):apply_requirements(contract,batch,'MMI 2x2')


def test_legacy_cli_routes_supervisor_without_old_intake(monkeypatch,tmp_path):
    import sys
    from rag.orchestration import legacy_cli as cli,supervisor_cli
    calls=[]
    monkeypatch.setattr(supervisor_cli,'main',lambda argv:calls.append(argv) or 7)
    monkeypatch.setattr(sys,'argv',['lc_design.py','--controller','supervisor','--backend','meep-sin3d',
                                    '--request','MMI 2x2','--max-iter','2','--no-retrieval','--output-dir',str(tmp_path)])
    assert cli.main()==7
    assert calls[0][:4]==['--mode','run','--solver-budget','2']
    assert '--no-retrieval' in calls[0]
    assert '--request' in calls[0]


def test_legacy_cli_never_routes_sin3d_to_synthetic(monkeypatch):
    import sys
    from rag.orchestration import cli
    monkeypatch.setattr(sys,'argv',['lc_design.py','--backend','meep-sin3d','--controller','agents','--request','MMI 2x2'])
    with pytest.raises(SystemExit) as exc:cli.main()
    assert exc.value.code==2


def test_probe_round_trip_calls_only_readonly_tool(tmp_path):
    from rag.orchestration.supervisor_cli import probe_supervisor
    session=make_session(tmp_path,[answer(name='supervisor_connection_test'),answer('OK')],[answer('unused')])
    state=probe_supervisor(session)
    assert state['status']=='probe_passed'
    assert state['solver_calls']==0
    assert state['probe_tool_calls']==1
    assert all(m.usage['calls']==0 for role,m in session.models.items() if role!='supervisor')


def test_supervisor_can_repair_over_budget_delegation(tmp_path):
    session=make_session(tmp_path,
        [answer(name='design_agent',args={'task':'Too many allowed','solver_calls':3},identifier='s1'),
         answer(name='design_agent',args={'task':'Use one job','solver_calls':1},identifier='s2'),
         answer(name='finish_campaign',args={'summary':'One measured candidate only.'},identifier='s3')],
        [answer(name='evaluate_candidate',args={'mmi_width_um':6,'mmi_length_um':40,'hypothesis':'test'},identifier='d1'),
         answer('One measured trial.')],
        budget=SupervisorBudget(solver_calls=1,verification_reserve=0,model_calls=15))
    state=session.run()
    assert state['solver_calls']==1
    assert state['status']=='nominal_feasible_unverified'
    assert any(event['kind']=='tool_rejected' for event in state['events'])
    assert len(state['delegations'])==1


def test_provider_component_usage_counts_when_total_omitted():
    from types import SimpleNamespace
    from rag.orchestration.usage import TrackedModel
    model=TrackedModel(None,'supervisor')
    model.record(SimpleNamespace(usage_metadata=None,response_metadata={'token_usage':{'prompt_tokens':7,'completion_tokens':3}}))
    assert model.usage['total_tokens']==10
    assert model.usage['unreported_calls']==0


def test_human_stop_before_solver_sends_no_job(tmp_path):
    from rag.orchestration.supervisor import CampaignStopped
    session=make_session(tmp_path,[answer('unused')],[answer('unused')])
    checkpoints=[]
    def human(stage,data):checkpoints.append(stage);return stage!='solver'
    session.human_checkpoint=human
    session.scope={'role':'design','remaining':2}
    with pytest.raises(CampaignStopped):session.evaluate(6,40,'human review')
    assert checkpoints==['solver']
    assert session.state['status']=='stopped_by_user'
    assert session.state['solver_calls']==0
    assert not session.state['history'][0]['submitted']
    assert session.simulator.calls==[]


def test_human_checkpoints_each_solver_in_batch(monkeypatch,tmp_path):
    import rag.orchestration.supervisor as module
    monkeypatch.setattr(module,'propose',lambda history,*a,**kw:({'mmi_width_um':5.5+len(history)*.1,'mmi_length_um':30.},{'phase':'fixture'}))
    session=make_session(tmp_path,[answer('unused')],[answer('unused')])
    checkpoints=[]
    session.human_checkpoint=lambda stage,data:checkpoints.append(stage) or True
    session.scope={'role':'design','remaining':2}
    session.bo_batch(2,None)
    assert checkpoints==['solver','solver']
    assert session.state['solver_calls']==2
    assert (session.folder/'events.jsonl').is_file()


def test_cli_output_optional_generates_unique_plan_folder(monkeypatch,tmp_path):
    from rag.orchestration import cli as supervisor_cli
    monkeypatch.setattr(supervisor_cli,'ROOT',tmp_path)
    args=['--mode','plan','--profile',str(PROFILE),'--use-profile-targets']
    assert supervisor_cli.main(args)==0
    assert supervisor_cli.main(args)==0
    folders=list((tmp_path/'data/processed/design_runs').glob('supervisor_plan_*'))
    assert len(folders)==2
    assert all((folder/'plan.json').is_file() for folder in folders)


def test_explicit_topology_overrides_bad_model_quote(tmp_path):
    request='Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB.'
    data={'facts':[{'field':'device_type','value':'mmi_2x2','quote':'mmi_2x2','unit':''}]}
    session=make_session(tmp_path,[answer('unused')],[answer('unused')],request=request,req=[answer(json.dumps(data))])
    result=session.delegate('requirements','Normalize')
    assert result['status']=='normalized'
    assert session.state['requirements_ready']
    assert session.models['requirements'].usage['calls']==0


def test_blocked_report_explains_no_solver(tmp_path):
    session=make_session(tmp_path,[answer('unused')],[answer('unused')])
    session.state.update(status='requirements_blocked',requirements_error='Bad quoted topology')
    session.write_report()
    report=(session.folder/'report.md').read_text()
    assert 'Bad quoted topology' in report
    assert 'Chưa gửi job solver' in report


def test_requirements_number_with_unit_is_normalized_without_retry(tmp_path):
    request='Nhờ bạn thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm.'
    data={'facts':[
        {'field':'max_imbalance_db','value':'0.2 dB','unit':'dB','quote':'imbalance tối đa 0.2 dB'},
        {'field':'min_bandwidth_nm','value':'80 nm','unit':'','quote':'bandwidth tối thiểu 80 nm'}]}
    session=make_session(tmp_path,[answer('unused')],[answer('unused')],request=request,req=[answer(json.dumps(data))])
    result=session.delegate('requirements','Normalize')
    assert result['status']=='normalized'
    assert session.contract.evaluation_spec()['max_imbalance_db']==.2
    assert session.contract.evaluation_spec()['min_bandwidth_nm']==80
    assert session.models['requirements'].usage['calls']==1
    assert session.state['solver_calls']==0


def test_combined_scalar_cannot_hide_conflicting_or_unquoted_unit():
    contract=SiNBaselineContract.load(PROFILE)
    for unit,quote in [('nm','imbalance 0.2 dB'),('dB','imbalance 0.3 dB')]:
        batch=RequirementBatch.model_validate({'facts':[{'field':'max_imbalance_db','value':'0.2 dB','unit':unit,'quote':quote}]})
        with pytest.raises(ValueError):apply_requirements(contract,batch,quote)


def test_complete_request_never_delegates_literal_decisions_to_llm(tmp_path):
    request='Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB, imbalance tối đa 0.2 dB, bandwidth tối thiểu 80 nm.'
    session=make_session(tmp_path,[answer('unused')],[answer('unused')],request=request,
                         req=[answer('{"questions":["chia đều needs 50:50"],"unsupported":["incorrect mapping"]}')])
    result=session.delegate('requirements','Normalize')
    assert result['status']=='normalized'
    assert session.models['requirements'].usage['calls']==0
    assert session.state['requirement_sources']['max_imbalance_db']['value']==.2
    assert session.state['requirement_sources']['min_bandwidth_nm']['value']==80
    assert session.state['solver_calls']==0


def test_explicit_parser_does_not_swallow_extra_constraints():
    from rag.orchestration.supervisor_contract import explicit_baseline_request
    request='Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB'
    for tail in (', SiN dày 450 nm', ', dùng TM', ', chia 70:30', ', chịu sai số 20 nm', ', EL tối đa 0.8 dB'):
        facts,complete,remainder=explicit_baseline_request(request+tail)
        if '0.8' in tail:
            with pytest.raises(ValueError,match='mâu thuẫn'):
                apply_requirements(SiNBaselineContract.load(PROFILE),RequirementBatch(facts=facts),request+tail)
        else:assert not complete


def test_research_model_timeout_preserves_successful_retrieval(tmp_path):
    from types import SimpleNamespace
    session=make_session(tmp_path,[answer('unused')],[answer('unused')])
    class Retriever:
        def invoke(self,query):return [SimpleNamespace(page_content='Retrieved MMI source.',metadata={'chunk_id':'c1','content_scope':'full_text'})]
    session.retriever=Retriever()
    def timeout(*args):raise TimeoutError('test synthesis timeout')
    session.invoke_text=timeout
    result=session.delegate('research','Find MMI evidence',queries=['MMI 2x2'])
    assert result['status']=='synthesis_failed_evidence_available'
    assert result['retrieval_status']=='succeeded'
    assert result['evidence_refs']==['E1']
    assert len(session.state['evidence'])==1
    assert session.state['solver_calls']==0
