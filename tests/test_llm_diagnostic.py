import importlib.util
from pathlib import Path
from types import SimpleNamespace
import httpx


def module():
    spec=importlib.util.spec_from_file_location('diagnose',Path('scripts/diagnose_llm.py'))
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


def settings():return SimpleNamespace(anythingllm_workspace='test',llm_model='Qwen',llm_api_key='SECRET',llm_api_base='https://test/api/v1/openai')


def test_diagnostic_sse_timings_no_reasoning_leak():
    text='data: {"choices":[{"delta":{"content":"PRIVATE"}}]}\n\ndata: [DONE]\n\n'
    events=[]
    with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(200,headers={'content-type':'text/event-stream'},text=text))) as client:
        result=module().probe(client,settings(),'PROMPT',emit=events.append)
    assert result['status']=='completed' and result['content_chars']==7 and 'first_token_s' in result
    assert 'PRIVATE' not in str(events) and 'SECRET' not in str(result)


def test_diagnostic_timeout_before_headers():
    def handle(request):raise httpx.ReadTimeout('no headers',request=request)
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result=module().probe(client,settings(),'PROMPT')
    assert result['status']=='failed' and result['error_type']=='ReadTimeout' and 'headers_s' not in result


def test_diagnostic_timeout_after_headers_before_first_event():
    class Body(httpx.SyncByteStream):
        def __iter__(self):raise httpx.ReadTimeout('no events');yield b''
    with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(200,headers={'content-type':'text/event-stream'},stream=Body()))) as client:
        result=module().probe(client,settings(),'PROMPT')
    assert result['status']=='failed' and result['stage']=='awaiting_first_event' and 'headers_s' in result


def test_thinking_tag_detected_across_chunks_without_leaking_text():
    import json
    events=[]
    for text in ['<thi','nk>PRIVATE','</think>OK']:
        events.append('data: '+json.dumps({'choices':[{'delta':{'content':text}}]})+'\n\n')
    body=''.join(events)+'data: [DONE]\n\n'
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,headers={'content-type':'text/event-stream'},text=body))) as client:
        result=module().probe(client,settings(),'PROMPT',emit=lambda _:None)
    assert result['thinking_tag_seen'] and result['thinking_close_tag_seen']
    assert 'PRIVATE' not in str(result)


def test_models_connect_timeout_not_mislabeled_workspace_and_report_saved(monkeypatch,tmp_path,capsys):
    import json,sys,pytest
    app=module();real_client=httpx.Client
    def handle(request):
        assert request.method=='GET'
        raise httpx.ConnectTimeout('timed out',request=request)
    monkeypatch.setattr(app,'load_lc_settings',settings)
    monkeypatch.setattr(app.httpx,'Client',lambda **kw:real_client(transport=httpx.MockTransport(handle)))
    output=tmp_path/'diagnostic.json'
    monkeypatch.setattr(sys,'argv',['diagnose','--chat','--output',str(output)])
    with pytest.raises(SystemExit) as exc:app.main()
    assert exc.value.code==1
    result=json.loads(output.read_text())
    assert result['models']['error_type']=='ConnectTimeout'
    assert result['chat']=={'status':'skipped','reason':'models_unavailable'}
    assert 'Workspace không hợp lệ' not in capsys.readouterr().out
