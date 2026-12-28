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


def test_supervisor_defaults_to_deepseek_without_local_key_leak(base,monkeypatch):
    with pytest.raises(ValueError,match='API_KEY'):
        load_agent_settings('supervisor',base)
    monkeypatch.setenv('AGENT_DESIGN_PROVIDER','deepseek')
    monkeypatch.setenv('AGENT_DESIGN_API_KEY','design-deepseek-secret')
    s=load_agent_settings('supervisor',base)
    assert s.llm_model=='deepseek-flash'
    assert s.llm_api_base=='https://api.deepseek.com'
    assert s.llm_api_key=='design-deepseek-secret'
    assert s.anythingllm_workspace is None
    monkeypatch.setenv('AGENT_SUPERVISOR_API_BASE','https://other-provider.invalid/v1')
    with pytest.raises(ValueError,match='API_KEY'):load_agent_settings('supervisor',base)


def test_supervisor_own_key_overrides_shared_design(base,monkeypatch):
    monkeypatch.setenv('DEEPSEEK_API_KEY','shared')
    monkeypatch.setenv('AGENT_SUPERVISOR_API_KEY','own')
    assert load_agent_settings('supervisor',base).llm_api_key=='own'


def test_supervised_factory_native_tools_only_disable_deepseek_thinking(base,monkeypatch):
    from types import SimpleNamespace
    from rag.orchestration import llm
    monkeypatch.setenv('DEEPSEEK_API_KEY','shared')
    for role in ('DESIGN','REVIEW'):
        monkeypatch.setenv('AGENT_'+role+'_PROVIDER','deepseek')
        monkeypatch.setenv('AGENT_'+role+'_MODEL','deepseek-flash')
    def build(s,extra_body=None):return SimpleNamespace(settings=s,extra_body=extra_body)
    monkeypatch.setattr(llm,'build_chat_model',build)
    models=llm.build_supervised_models(base)
    assert set(models)=={'supervisor','requirements','research','design','review'}
    for role in ('supervisor','design','review'):
        assert models[role].model.extra_body=={'thinking':{'type':'disabled'}}
        assert models[role].model.settings.llm_api_key=='shared'
    for role in ('requirements','research'):
        assert models[role].model.extra_body is None
        assert models[role].model.settings.llm_api_key=='local-secret'
