from dataclasses import replace
import pytest
from rag.orchestration.config import LCSettings, load_agent_settings, AGENT_ROLES

@pytest.fixture
def base(monkeypatch):
    import os
    for k in list(os.environ):
        if k.startswith('AGENT_') or k in ('DEEPSEEK_API_KEY','OPENAI_API_KEY','GOOGLE_API_KEY'):
            monkeypatch.delenv(k)
    return LCSettings(llm_model='Qwen',llm_api_base='https://local/api/v1/openai',
                      llm_api_key='local-secret',anythingllm_workspace='workspace')

def test_inherit(base):
    for role in AGENT_ROLES:assert load_agent_settings(role,base)==base

def test_deepseek_separates_routing_and_credentials(base,monkeypatch):
    monkeypatch.setenv('AGENT_DESIGN_PROVIDER','deepseek')
    monkeypatch.setenv('AGENT_DESIGN_MODEL','deepseek-flash')
    with pytest.raises(ValueError,match='API_KEY'):load_agent_settings('design',base)
    monkeypatch.setenv('DEEPSEEK_API_KEY','shared')
    s=load_agent_settings('design',base)
    assert s.llm_api_base=='https://api.deepseek.com'
    assert s.llm_api_key=='shared' and s.anythingllm_workspace is None
    assert load_agent_settings('research',base)==base
    monkeypatch.setenv('AGENT_DESIGN_API_KEY','individual')
    assert load_agent_settings('design',base).llm_api_key=='individual'

def test_changed_endpoint_cannot_leak_local_key(base,monkeypatch):
    monkeypatch.setenv('AGENT_REVIEW_API_BASE','https://other/v1')
    monkeypatch.setenv('AGENT_REVIEW_MODEL','other')
    with pytest.raises(ValueError,match='API_KEY'):load_agent_settings('review',base)

def test_timeout_and_provider_validation(base,monkeypatch):
    monkeypatch.setenv('AGENT_DESIGN_TIMEOUT','nan')
    with pytest.raises(ValueError,match='TIMEOUT'):load_agent_settings('design',base)
    monkeypatch.setenv('AGENT_REVIEW_PROVIDER','typo')
    with pytest.raises(ValueError,match='PROVIDER'):load_agent_settings('review',base)

def test_factory_passes_each_role_settings(base,monkeypatch):
    from rag.orchestration import llm
    monkeypatch.setenv('AGENT_REVIEW_MODEL','review-model')
    monkeypatch.setattr(llm,'build_chat_model',lambda s:s)
    models=llm.build_agent_models(base)
    assert models['review'].llm_model=='review-model'
    assert models['design'].llm_model=='Qwen'
