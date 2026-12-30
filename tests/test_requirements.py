import asyncio
import importlib.util
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest
from rag.orchestration.requirements import Fact, RequirementsIntake, normalize, collect_cli, EXAMPLE_SPEC
from rag.orchestration.session import DesignSession
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.retriever import NullRetriever
from rag.orchestration.eda.optimizer import OptimizerConfig


class Model:
    def __init__(self,*responses):self.responses=iter(responses)
    def invoke(self,prompt):
        value=next(self.responses)
        return SimpleNamespace(content=json.dumps(value,ensure_ascii=False) if isinstance(value,dict) else value)


def fact(field,value,unit,quote):return dict(field=field,value=value,unit=unit,quote=quote)


@pytest.mark.parametrize('field,value,unit,quote,expected',[
 ('center_wavelength_um','1550','nm','1550 nm',1.55),
 ('mmi_width_um','0,004','mm','0,004 mm',4.),
 ('wg_width_nm','0.5','µm','0.5 µm',500.),
 ('max_phase_error_deg','0.1','rad','0.1 rad',5.729577951),
 ('max_excess_loss_db','0,5','dB','0,5 dB',.5)])
def test_python_units(field,value,unit,quote,expected):
    assert normalize(Fact(**fact(field,value,unit,quote)),quote)==pytest.approx(expected)


@pytest.mark.parametrize('value,unit,quote', [('1','nm','10 nm'),('1550','um','1550 nm'),('1550','','1550'),('nan','nm','nan nm')])
def test_unit_or_number_guess_rejected(value,unit,quote):
    with pytest.raises(ValueError):normalize(Fact(**fact('center_wavelength_um',value,unit,quote)),quote)


def test_missing_fields_not_silently_filled_and_confirm_gate():
    text='MMI 2x2 chia đều tại 1550 nm'
    intake=RequirementsIntake(Model(dict(facts=[fact('device_type','mmi_2x2','', 'MMI 2x2'),
        fact('split_ratio','50:50','','chia đều'),fact('center_wavelength_um','1550','nm','1550 nm')])))
    intake.submit(text)
    assert intake.values['center_wavelength_um']==1.55 and 'max_excess_loss_db' not in intake.values
    with pytest.raises(ValueError):intake.confirm()
    intake.submit('dùng mẫu thử');spec,receipt=intake.confirm()
    assert receipt['sources']['core_index']['kind']=='accepted_example'
    assert receipt['sources']['center_wavelength_um']['kind']=='user'
    spec.device['mmi_width_um']=5
    with pytest.raises(ValueError,match='thay đổi'):
        DesignSession(spec,requirements=receipt,retriever=NullRetriever(),simulator=SyntheticMMISimulator())


def test_conflict_blocks_until_correction_and_proposals_cannot_clear_errors():
    intake=RequirementsIntake(Model(dict(facts=[fact('max_excess_loss_db','1','dB','1 dB'),fact('max_excess_loss_db','2','dB','2 dB')]),
                                    dict(facts=[fact('max_excess_loss_db','0.5','dB','0.5 dB')])))
    intake.submit('EL 1 dB hoặc 2 dB');intake.submit('dùng mẫu thử')
    with pytest.raises(ValueError):intake.confirm()
    intake.submit('Sửa EL thành 0.5 dB');spec,receipt=intake.confirm()
    assert spec.max_excess_loss_db==.5 and receipt['confirmed']


def test_skip_optional_only_explicit():
    assert normalize(Fact(field='min_return_loss_db',value=None,quote='bỏ return loss',disabled=True),'bỏ return loss') is None
    with pytest.raises(ValueError):normalize(Fact(field='min_return_loss_db',value=None,quote='return loss',disabled=True),'return loss')


@pytest.mark.parametrize('key,value',[('core_index',1.2),('wavelength_span_um',.01),('mmi_width_um',.1),('max_excess_loss_db',-1.)])
def test_cross_field_and_geometry_validation(key,value):
    intake=RequirementsIntake(None);intake.submit('dùng mẫu thử');intake.values[key]=value
    with pytest.raises(ValueError):intake.confirm()


def test_cli_cancellation_does_not_return_runnable_spec():
    model=Model({'facts':[]})
    assert collect_cli(model,'thiết kế',read=lambda _: 'hủy',write=lambda _:None) is None


def test_cli_asks_missing_then_review_then_confirm():
    answers=iter(['dùng mẫu thử','xác nhận'])
    output=[]
    spec,receipt=collect_cli(Model({'facts':[]}), 'thiết kế',read=lambda _:next(answers),write=output.append)
    reviews=[x for x in output if x.startswith('##')]
    assert len(reviews)==2 and 'CHƯA CÓ' in reviews[0] and 'accepted_example' in reviews[1]
    assert receipt['confirmed_spec']==asdict(spec)


def test_invalid_json_never_confirms_old_draft():
    intake=RequirementsIntake(Model('bad JSON','bad JSON'));intake.submit('dùng mẫu thử')
    with pytest.raises(ValueError):intake.submit('sửa EL')
    assert not intake.confirmed
    with pytest.raises(ValueError):intake.confirm()


def test_confirmed_audit_survives_run(tmp_path):
    intake=RequirementsIntake(None);intake.submit('dùng mẫu thử');spec,receipt=intake.confirm()
    session=DesignSession(spec,requirements=receipt,retriever=NullRetriever(),simulator=SyntheticMMISimulator(),
                          max_iterations=1,optimizer=OptimizerConfig(method='random'),root=tmp_path)
    state=session.advance()
    saved=json.loads((session.folder/'history.json').read_text())
    assert saved['requirements']['confirmed'] and saved['requirements']['spec_sha256']==receipt['spec_sha256']


def test_chainlit_does_not_start_before_confirmation_and_rejects_stale_token(monkeypatch):
    mod=importlib.util.spec_from_file_location('intake_chainlit',Path('scripts/chainlit_app.py'))
    app=importlib.util.module_from_spec(mod);mod.loader.exec_module(app)
    storage={'operation_lock':asyncio.Lock(),'design_options':{},'chat_profile':app.FULL}
    monkeypatch.setattr(app.cl,'user_session',SimpleNamespace(get=storage.get,set=storage.__setitem__))
    sent=[]
    class Message:
        def __init__(self,**kw):sent.append(kw)
        async def send(self):pass
    monkeypatch.setattr(app.cl,'Message',Message)
    calls=[]
    def build(*args):calls.append(args);return object()
    monkeypatch.setattr(app,'build_design',build)
    async def advance(design):pass
    monkeypatch.setattr(app,'advance_design',advance)
    async def run():
        await app.start_design(None)
        assert not calls and sent[-1]['actions']
        token=storage['spec_token']
        await app.confirm_spec(SimpleNamespace(payload={'token':'stale'}));assert not calls
        await app.confirm_spec(SimpleNamespace(payload={'token':token}));assert len(calls)==1
        await app.confirm_spec(SimpleNamespace(payload={'token':token}));assert len(calls)==1
    asyncio.run(run())



def test_legacy_cli_request_runs_only_confirmed_spec(monkeypatch,tmp_path):
    import sys
    from rag.orchestration import legacy_cli as cli
    model=Model({'facts':[]})
    monkeypatch.setattr('rag.orchestration.llm.build_chat_model',lambda *a,**k:model)
    answers=iter(['dùng mẫu thử','xác nhận'])
    monkeypatch.setattr('builtins.input',lambda _:next(answers))
    monkeypatch.setattr(sys,'argv',['rag-design','--request','thiết kế','--backend','synthetic',
        '--no-retrieval','--controller','bo','--max-iter','1','--optimizer','random','--output-dir',str(tmp_path)])
    cli.main()
    saved=json.loads(next(tmp_path.glob('*/history.json')).read_text())
    assert saved['requirements']['confirmed'] and len(saved['history'])==1
    assert saved['spec']==saved['requirements']['confirmed_spec']


def test_legacy_cli_cancellation_never_builds_design(monkeypatch):
    import sys
    from rag.orchestration import legacy_cli as cli
    monkeypatch.setattr('rag.orchestration.llm.build_chat_model',lambda *a,**k:Model({'facts':[]}))
    monkeypatch.setattr('builtins.input',lambda _:'hủy')
    def boom(*a,**k):raise AssertionError('Không được tạo DesignSession trước xác nhận')
    monkeypatch.setattr(cli,'DesignSession',boom)
    monkeypatch.setattr(sys,'argv',['rag-design','--request','thiết kế','--backend','meep'])
    cli.main()


def test_bandwidth_remains_centered_when_optional_metrics_disabled():
    from rag.orchestration.eda.spec import evaluate_spec
    intake=RequirementsIntake(None);intake.submit('dùng mẫu thử')
    for k in ['max_insertion_loss_db','max_phase_error_deg','min_return_loss_db']:intake.values[k]=None
    spec,_=intake.confirm()
    metrics={'spectrum':{'wavelengths_um':[1.5,1.525,1.55,1.575,1.6],
                        'excess_loss_db':[.1,.1,2.,.1,.1], 'imbalance_db':[.1]*5}}
    assert evaluate_spec(metrics,spec)['bandwidth_nm']==0


def test_streamed_thinking_and_json_merged_only_after_complete():
    from rag.orchestration.requirements import extraction_response
    class StreamModel:
        def stream(self,prompt):
            for part in ['<think>reasoning','</think>','{"facts":', '[],"questions":[]}']:
                yield SimpleNamespace(content=part)
        def invoke(self,prompt):raise AssertionError('Không gọi lại invoke sau stream')
    events=[]
    intake=RequirementsIntake(StreamModel());intake.submit('thiết kế',progress=events.append)
    assert not intake.values and not intake.errors and events
    assert all('reasoning' not in event for event in events)


def test_interrupted_stream_never_opens_confirmation_gate():
    class StreamModel:
        def stream(self,prompt):
            yield SimpleNamespace(content='{"facts":[')
            raise TimeoutError('upstream stopped')
    intake=RequirementsIntake(StreamModel());intake.submit('dùng mẫu thử')
    with pytest.raises(ValueError,match='TimeoutError'):intake.submit('EL 0.5 dB')
    with pytest.raises(ValueError):intake.confirm()


def test_stream_limits_close_generator():
    from rag.orchestration.requirements import extraction_response
    closed=[]
    class StreamModel:
        def stream(self,prompt):
            try:yield SimpleNamespace(content='x'*100)
            finally:closed.append(True)
    with pytest.raises(ValueError,match='độ dài'):extraction_response(StreamModel(),[],max_chars=10)
    assert closed==[True]


def test_openai_sse_intake_to_confirmed_simulation(tmp_path):
    import httpx
    from langchain_openai import ChatOpenAI
    text='MMI 2x2 chia đều tại 1550 nm'
    response={'facts':[fact('device_type','mmi_2x2','','MMI 2x2'),fact('split_ratio','50:50','','chia đều'),
                       fact('center_wavelength_um','1550','nm','1550 nm')],'questions':[]}
    def handle(request):
        payload=json.loads(request.content)
        assert payload['stream'] is True and payload['model']=='my-workspace'
        content=json.dumps(response,ensure_ascii=False)
        events=[]
        for chunk in ['<think>private</think>',content]:
            event={'id':'test','object':'chat.completion.chunk','created':0,'model':'my-workspace',
                   'choices':[{'index':0,'delta':{'role':'assistant','content':chunk},'finish_reason':None}]}
            events.append('data: '+json.dumps(event)+'\n\n')
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=''.join(events)+'data: [DONE]\n\n')
    model=ChatOpenAI(model='my-workspace',api_key='test',base_url='https://example.test/api/v1/openai',max_retries=0,
                    http_client=httpx.Client(transport=httpx.MockTransport(handle)))
    intake=RequirementsIntake(model);intake.submit(text)
    assert intake.values['center_wavelength_um']==1.55 and intake.missing
    intake.submit('dùng mẫu thử');spec,receipt=intake.confirm()
    state=DesignSession(spec,requirements=receipt,retriever=NullRetriever(),simulator=SyntheticMMISimulator(),
                        max_iterations=1,optimizer=OptimizerConfig(method='random'),root=tmp_path).advance()
    assert state['requirements']['confirmed'] and len(state['history'])==1


def test_transport_hints_distinguish_connection_and_generation_wait():
    import httpx
    from rag.orchestration.errors import connection_hint
    try:
        try:raise httpx.ConnectTimeout('connect')
        except Exception as inner:raise RuntimeError('wrapper') from inner
    except RuntimeError as error:
        assert 'Chưa kết nối' in connection_hint(error)
    assert 'chờ dữ liệu' in connection_hint(httpx.ReadTimeout('read'))
    assert connection_hint(ValueError('bad JSON'))==''


def test_field_questions_from_live_qwen_resolve_only_when_field_answered():
    response={'facts':[fact('center_wavelength_um','1550','nm','1550 nm')],
              'questions':[{'field':'wavelength_span_um','question':'Độ rộng phổ là bao nhiêu?'}]}
    intake=RequirementsIntake(Model(response))
    intake.submit('1550 nm')
    assert intake.field_questions=={'wavelength_span_um':'Độ rộng phổ là bao nhiêu?'}
    assert 'Độ rộng dải khảo sát' in intake.review()
    assert 'Độ rộng phổ là bao nhiêu?' not in intake.review()  # missing labels are shown once
    with pytest.raises(ValueError):intake.confirm()
    intake.submit('dùng mẫu thử');assert not intake.field_questions
    spec,receipt=intake.confirm()
    assert spec.wavelength_span_um==.1 and receipt['extractions'][0]['questions'][0]['field']=='wavelength_span_um'


def test_unscoped_or_already_present_field_question_still_blocks_confirmation():
    intake=RequirementsIntake(Model({'facts':[], 'questions':[{'field':'core_index','question':'Chiết suất này là hiệu dụng hay vật liệu?'}]}))
    intake.submit('dùng mẫu thử')
    intake.submit('xem lại chiết suất')
    with pytest.raises(ValueError):intake.confirm()
    intake.submit('dùng mẫu thử')
    with pytest.raises(ValueError):intake.confirm()


def test_malformed_output_repaired_once_without_defaults():
    intake=RequirementsIntake(Model('{"facts":[],"questions":[],"questions":[]}',
        {'facts':[fact('center_wavelength_um','1550','nm','1550 nm')],'questions':[]}))
    intake.submit('1550 nm')
    assert intake.format_repairs==1 and intake.values=={'center_wavelength_um':1.55}
    with pytest.raises(ValueError):intake.confirm()


def test_repeated_bad_format_stays_blocked():
    intake=RequirementsIntake(Model('{} {}','bad JSON'))
    with pytest.raises(ValueError):intake.submit('thiết kế')
    assert intake.format_repairs==1
    with pytest.raises(ValueError):intake.confirm()


@pytest.mark.parametrize('args',[[],['--backend','meep','--max-iter','1'],['--max-el','1']])
def test_legacy_cli_without_ctkt_never_invents_spec(monkeypatch,args):
    import sys
    from rag.orchestration import legacy_cli as cli
    monkeypatch.setattr(sys,'argv',['rag-design',*args])
    def boom(*a,**kw):raise AssertionError('Không được tạo phiên khi chưa có CTKT')
    monkeypatch.setattr(cli,'DesignSession',boom)
    with pytest.raises(SystemExit) as error:cli.main()
    assert error.value.code==2


def test_legacy_cli_empty_ctkt_rejected_before_model(monkeypatch):
    import sys
    from rag.orchestration import legacy_cli as cli
    monkeypatch.setattr(sys,'argv',['rag-design','--request','   '])
    monkeypatch.setattr('rag.orchestration.llm.build_chat_model',lambda *a,**k:pytest.fail('Chưa được gọi model'))
    with pytest.raises(SystemExit) as error:cli.main()
    assert error.value.code==2


@pytest.mark.parametrize('command',['hủy','huỷ','HUỶ','huy',' huỷ  ','huy bo','hủy!','cancel','huy\u0309','hu\u0309y'])
def test_cancel_variants_never_reach_llm(command):
    class NoModel:
        def invoke(self,*args):pytest.fail('Lệnh hủy không được gửi sang LLM')
    assert collect_cli(NoModel(),command,read=lambda _:pytest.fail('Không được hỏi tiếp'),write=lambda _:None) is None


def test_cancel_after_incomplete_confirmation_does_not_extract_again():
    model=Model({'facts':[]})
    answers=iter(['xác nhận','huỷ'])
    assert collect_cli(model,'thiết kế',read=lambda _:next(answers),write=lambda _:None) is None


def test_cancel_after_invalid_json_does_not_enter_repair_again():
    model=Model('bad JSON','bad JSON')
    assert collect_cli(model,'thiết kế',read=lambda _:'huỷ',write=lambda _:None) is None


def test_direct_intake_control_does_not_call_model():
    intake=RequirementsIntake(None)
    with pytest.raises(ValueError,match='Lệnh điều khiển'):intake.submit('huỷ')


def test_ui_cancel_variant_is_local_and_confirm_hint_preserves_button(monkeypatch):
    mod=importlib.util.spec_from_file_location('commands_chainlit',Path('scripts/chainlit_app.py'))
    app=importlib.util.module_from_spec(mod);mod.loader.exec_module(app)
    storage={'intake':object(),'spec_token':'valid-token'}
    monkeypatch.setattr(app.cl,'user_session',SimpleNamespace(get=storage.get,set=storage.__setitem__))
    class Message:
        def __init__(self,**kw):pass
        async def send(self):pass
    monkeypatch.setattr(app.cl,'Message',Message)
    monkeypatch.setattr('rag.orchestration.llm.build_chat_model',lambda *a,**k:pytest.fail('Lệnh điều khiển không gọi LLM'))
    async def run():
        await app.intake_message('xác nhận')
        assert storage['spec_token']=='valid-token'
        await app.intake_message('huỷ')
        assert storage['intake'] is None and storage['spec_token'] is None
    asyncio.run(run())


@pytest.mark.parametrize('proposal',['dùng mẫu thử','DÙNG MẪU THỬ','dung mau thu',' dùng   mẫu thử ','du\u0300ng ma\u0302\u0303u thu\u031b\u0309'])
@pytest.mark.parametrize('confirmation',['xác nhận','XÁC NHẬN','xac nhan','xa\u0301c nha\u0323\u0302n'])
def test_proposal_and_confirmation_variants_are_local(proposal,confirmation):
    class NoModel:
        def invoke(self,*a):pytest.fail('Đề xuất/xác nhận không được gửi tới LLM')
    answers=iter([confirmation])
    spec,receipt=collect_cli(NoModel(),proposal,read=lambda _:next(answers),write=lambda _:None)
    assert receipt['confirmed'] and spec.center_wavelength_um==1.55
    assert all(s['kind']=='accepted_example' for s in receipt['sources'].values())


@pytest.mark.parametrize('text',['MMI 2x2 chia đều','MMI 2×2 tỷ lệ 50:50','MMI2X2 chia đôi','MMI coupler 2x2 equal split'])
def test_explicit_device_context_survives_llm_omission_or_bad_quote(text):
    model=Model({'facts':[fact('device_type','2x2','','2x2')],'questions':[]})
    intake=RequirementsIntake(model);intake.submit(text)
    assert intake.values['device_type']=='mmi_2x2'
    assert intake.values['split_ratio']=='50:50'
    assert not intake.errors
    assert intake.sources['device_type']['extraction']=='literal_context'


def test_proposal_recovers_literal_context_from_failed_extraction():
    intake=RequirementsIntake(Model('bad','bad'))
    with pytest.raises(ValueError):intake.submit('MMI 2x2 chia đều')
    intake.submit('đề xuất')
    assert intake.values['device_type']=='mmi_2x2' and intake.values['split_ratio']=='50:50'
    assert 'center_wavelength_um' not in intake.values
    with pytest.raises(ValueError):intake.confirm()


@pytest.mark.parametrize('text',['MMI 1x2 50:50','MMI 2x2 tỷ lệ 70:30','MMI 2x2 chia đều hoặc 70:30'])
def test_literal_context_does_not_infer_unsupported_or_ambiguous_fields(text):
    from rag.orchestration.requirements import explicit_device_context
    fields={f['field'] for f in explicit_device_context(text)}
    if '1x2' in text:assert 'device_type' not in fields
    else:assert 'split_ratio' not in fields


def test_user_log_question_quote_does_not_discard_valid_facts():
    text='Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB'
    payload={'facts':[fact('center_wavelength_um','1550','nm','1550 nm'),fact('max_excess_loss_db','0.5','dB','0.5 dB')],
        'questions':[{'field':'split_ratio','question':'Please confirm','quote':'2x2 chia đều','reasoning':'implies equal split'},
                     {'field':'wavelength_span_um','question':'Please specify span','quote':''}]}
    model=Model(payload);intake=RequirementsIntake(model);intake.submit(text)
    assert intake.values=={'device_type':'mmi_2x2','split_ratio':'50:50','center_wavelength_um':1.55,'max_excess_loss_db':.5}
    assert not intake.errors and not intake.questions and intake.format_repairs==0
    assert 'wavelength_span_um' in intake.missing


def test_user_literals_survive_bad_json_and_never_become_rag_evidence():
    text='Thiết kế MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB'
    intake=RequirementsIntake(Model('bad JSON','bad JSON'))
    with pytest.raises(ValueError):intake.submit(text)
    assert intake.values['center_wavelength_um']==1.55 and intake.values['max_excess_loss_db']==.5
    assert intake.values['device_type']=='mmi_2x2' and intake.sources['center_wavelength_um']['kind']=='user'
    assert 'max_imbalance_db' in intake.missing
    with pytest.raises(ValueError):intake.confirm()  # other unresolved extraction issues stay blocked


def test_literal_parser_does_not_pick_between_two_center_values():
    from rag.orchestration.requirements import explicit_user_facts
    fields={f['field'] for f in explicit_user_facts('tại 1310 nm hoặc tại 1550 nm')}
    assert 'center_wavelength_um' not in fields


def test_reviewed_table_recovers_format_failure_without_llm_loop():
    text='MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB'
    intake=RequirementsIntake(Model('bad JSON','bad JSON'))
    with pytest.raises(ValueError):intake.submit(text)
    intake.submit('đề xuất');intake.submit('chấp nhận giả định')
    assert not intake.missing
    with pytest.raises(ValueError):intake.confirm()  # background callers cannot bypass review
    spec,receipt=intake.confirm(reviewed=True)
    assert spec.max_excess_loss_db==.5 and receipt['acknowledged_warnings']
    assert not intake.errors and receipt['sources']['core_index']['kind']=='accepted_engineering_assumption'


def test_cli_complete_table_explicit_confirm_can_acknowledge_format_warning():
    answers=iter(['đề xuất','chấp nhận giả định','xac nhan'])
    spec,receipt=collect_cli(Model('bad','bad'),'MMI 2x2 chia đều tại 1550 nm, EL tối đa 0.5 dB',
        read=lambda _:next(answers),write=lambda _:None)
    assert spec.center_wavelength_um==1.55 and receipt['confirmed'] and receipt['acknowledged_warnings']


def test_reviewed_table_cannot_bypass_semantic_or_geometry_errors():
    intake=RequirementsIntake(None);intake.submit('dùng mẫu thử')
    intake.errors=['Hai giá trị EL mâu thuẫn']
    with pytest.raises(ValueError):intake.confirm(reviewed=True)
    intake.errors=[];intake.values['core_index']=1.1
    with pytest.raises(ValueError):intake.confirm(reviewed=True)
