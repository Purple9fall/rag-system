"""Tạo chat model của LangChain từ cùng biến .env mà rag.generation đang dùng."""
from __future__ import annotations

from .config import LCSettings, load_lc_settings


def build_chat_model(settings: LCSettings | None = None, *, timeout: float | None = None,
                     extra_body: dict | None = None):
    """Trả về BaseChatModel.

    - openai_compatible: OpenAI hoặc dịch vụ tương thích (Groq, Gemini qua endpoint
      OpenAI, Mistral...) qua LLM_API_BASE.
    - google_genai: gọi Gemini trực tiếp (cần GOOGLE_API_KEY, gói langchain-google-genai).
      Dùng khi `thought_signature` của Gemini 3 bị mất qua endpoint OpenAI-compatible.

    Không truyền temperature: một số model Gemini mới không chấp nhận.
    """
    s = settings or load_lc_settings()
    timeout = s.llm_timeout if timeout is None else timeout
    if s.llm_provider == "google_genai":
        from langchain.chat_models import init_chat_model

        # Reuse the existing Gemini key if GOOGLE_API_KEY is not set.
        import os
        key = s.llm_api_key or os.getenv("GOOGLE_API_KEY")
        return init_chat_model(s.llm_model, model_provider="google_genai", api_key=key, max_retries=0, timeout=timeout)

    from langchain_openai import ChatOpenAI

    if not s.llm_api_key:
        raise RuntimeError("Thiếu LLM_API_KEY (hoặc OPENAI_API_KEY) trong .env")
    if s.llm_api_base and '/api/v1/openai' in s.llm_api_base and not s.anythingllm_workspace:
        raise RuntimeError('AnythingLLM requires LC_ANYTHINGLLM_WORKSPACE from /api/v1/openai/models; Qwen3.5-4B is the underlying model, not the workspace slug')
    kwargs = {"model": s.anythingllm_workspace or s.llm_model, "api_key": s.llm_api_key, "max_retries": 0, "timeout": timeout}
    if s.llm_api_base:
        kwargs["base_url"] = s.llm_api_base
    if extra_body:
        kwargs['extra_body'] = extra_body
    return ChatOpenAI(**kwargs)


def build_agent_models(settings: LCSettings | None = None):
    """Build four independently configured role clients; does not send requests."""
    from .config import AGENT_ROLES, load_agent_settings
    base = settings or load_lc_settings()
    from .usage import TrackedModel
    return {role: TrackedModel(build_chat_model(load_agent_settings(role, base)),role) for role in AGENT_ROLES}


def build_supervised_models(settings: LCSettings | None = None):
    """Five role clients. Native DeepSeek tool loops explicitly disable thinking.

    ChatOpenAI does not round-trip DeepSeek reasoning_content, which thinking-mode
    tool calls require. Existing Qwen settings and legacy clients are unchanged.
    """
    from .config import AGENT_ROLES, load_agent_settings
    from .usage import TrackedModel
    base = settings or load_lc_settings()
    models = {}
    for role in ('supervisor', *AGENT_ROLES):
        resolved = load_agent_settings(role, base)
        body = None
        if role in ('supervisor', 'design', 'review') and 'api.deepseek.com' in (resolved.llm_api_base or ''):
            body = {'thinking': {'type': 'disabled'}}
        models[role] = TrackedModel(build_chat_model(resolved, extra_body=body), role)
    return models
