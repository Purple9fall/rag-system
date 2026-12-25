from types import SimpleNamespace
import pytest
from rag.orchestration.config import LCSettings,load_lc_settings
from rag.orchestration.llm import build_chat_model
from rag.orchestration.design_graph import _advise


def test_anythingllm_uses_workspace_not_backing_model():
    settings=LCSettings(llm_model='Qwen3.5-4B',llm_api_base='https://example.test/api/v1/openai',
                        llm_api_key='test-key',anythingllm_workspace='photonics')
    model=build_chat_model(settings)
    assert model.model_name=='photonics'
    with pytest.raises(RuntimeError,match='workspace'):
        build_chat_model(LCSettings(llm_api_base=settings.llm_api_base,llm_api_key='test-key'))


def test_prompt_json_does_not_require_tool_calling(monkeypatch):
    monkeypatch.setenv('LC_STRUCTURED_METHOD','prompt')
    class Model:
        def invoke(self,messages):
            assert 'schema' in messages[0][1]
            return SimpleNamespace(content='<think>reasoning</think>```json\n{"bound_overrides":{"mmi_length_um":[15,20]},"rationale":"test"}\n```')
    result=_advise(Model(),{}, {},{},[dict(ref='E1',file_name='fixture',scope='full_text',text='test')])
    assert result['bound_overrides']['mmi_length_um']==[15,20]


def test_lc_settings_override_shared_generation(monkeypatch):
    monkeypatch.setenv('LC_LLM_MODEL','Qwen3.5-4B')
    monkeypatch.setenv('LC_LLM_API_BASE','https://example.test/api/v1/openai')
    monkeypatch.setenv('LC_LLM_API_KEY','test-key')
    monkeypatch.setenv('LC_ANYTHINGLLM_WORKSPACE','photonics')
    settings=load_lc_settings()
    assert settings.llm_model=='Qwen3.5-4B' and settings.anythingllm_workspace=='photonics'
    assert settings.llm_api_key=='test-key'


def test_qwen_compatible_http_drives_advice_and_summary(tmp_path,monkeypatch):
    import httpx,json
    from langchain_openai import ChatOpenAI
    from langchain_core.documents import Document
    from rag.orchestration.retriever import NullRetriever
    from rag.orchestration.session import DesignSession
    from rag.orchestration.eda.spec import DesignSpec
    from rag.orchestration.eda.simulators import SyntheticMMISimulator
    from rag.orchestration.eda.optimizer import OptimizerConfig
    monkeypatch.setenv('LC_STRUCTURED_METHOD','prompt')
    calls=[]
    def respond(request):
        body=json.loads(request.content);calls.append(body)
        assert body['model']=='photonics' and 'tools' not in body
        content='{"bound_overrides":{},"rationale":"fixture"}' if 'schema' in body['messages'][0]['content'] else 'Kết quả kiểm thử.'
        return httpx.Response(200,json={'id':'test','object':'chat.completion','created':0,'model':'photonics',
            'choices':[{'index':0,'message':{'role':'assistant','content':content},'finish_reason':'stop'}]})
    class Retriever(NullRetriever):
        def _get_relevant_documents(self,query,*,run_manager=None):
            return [Document(page_content='MMI fixture',metadata={'file_name':'fixture','chunk_index':0})]
    model=ChatOpenAI(model='photonics',api_key='test',base_url='https://example.test/api/v1/openai',
                     http_client=httpx.Client(transport=httpx.MockTransport(respond)),max_retries=0)
    spec=DesignSpec(max_insertion_loss_db=4.6,max_phase_error_deg=5,min_return_loss_db=20,min_bandwidth_nm=50)
    state=DesignSession(spec,retriever=Retriever(),simulator=SyntheticMMISimulator(),llm=model,max_iterations=1,
                        optimizer=OptimizerConfig(method='random'),root=tmp_path).advance()
    assert len(calls)==2 and state['advice']['rationale']=='fixture'
    assert 'Kết quả kiểm thử.' in state['report']
    assert len(state['history'][0]['evaluation']['checks'])==6
    assert (next(tmp_path.iterdir())/'convergence.png').exists()
