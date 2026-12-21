"""Tạo chat model của LangChain từ cùng biến .env mà rag.generation đang dùng."""
from __future__ import annotations

from .config import LCSettings, load_lc_settings


def build_chat_model(settings: LCSettings | None = None):
    """Trả về BaseChatModel.

    - openai_compatible: OpenAI hoặc dịch vụ tương thích (Groq, Gemini qua endpoint
      OpenAI, Mistral...) qua LLM_API_BASE.
    - google_genai: gọi Gemini trực tiếp (cần GOOGLE_API_KEY, gói langchain-google-genai).
      Dùng khi `thought_signature` của Gemini 3 bị mất qua endpoint OpenAI-compatible.

    Không truyền temperature: một số model Gemini mới không chấp nhận.
    """
    s = settings or load_lc_settings()
    if s.llm_provider == "google_genai":
        from langchain.chat_models import init_chat_model

        # Reuse the existing Gemini key if GOOGLE_API_KEY is not set.
        import os
        key = os.getenv("GOOGLE_API_KEY") or s.llm_api_key
        return init_chat_model(s.llm_model, model_provider="google_genai", api_key=key, max_retries=0, timeout=120)

    from langchain_openai import ChatOpenAI

    if not s.llm_api_key:
        raise RuntimeError("Thiếu LLM_API_KEY (hoặc OPENAI_API_KEY) trong .env")
    kwargs = {"model": s.llm_model, "api_key": s.llm_api_key, "max_retries": 0, "timeout": 120}
    if s.llm_api_base:
        kwargs["base_url"] = s.llm_api_base
    return ChatOpenAI(**kwargs)
