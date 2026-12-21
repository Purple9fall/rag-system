"""Cấu hình riêng cho lớp LangChain, đọc từ .env (không sửa rag.config)."""
from __future__ import annotations

import os
from dataclasses import dataclass

PROVIDERS = {"openai_compatible", "google_genai"}
BACKENDS = {"synthetic", "meep"}


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value.strip()


@dataclass(frozen=True)
class LCSettings:
    llm_provider: str = "openai_compatible"
    llm_model: str = "gpt-4o-mini"
    llm_api_base: str | None = None
    llm_api_key: str | None = None
    top_k: int = 5
    max_iterations: int = 8
    eda_backend: str = "synthetic"

    @property
    def recursion_limit(self) -> int:
        # Mỗi vòng thiết kế đi qua ~4 node (propose, check, simulate, evaluate).
        return 4 * self.max_iterations + 12


def load_lc_settings() -> LCSettings:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # python-dotenv là dependency của project, nhưng không bắt buộc ở đây
        pass
    provider = _env("LC_LLM_PROVIDER", "openai_compatible")
    backend = _env("EDA_BACKEND", "synthetic")
    if provider not in PROVIDERS:
        raise ValueError(f"LC_LLM_PROVIDER phải là một trong {sorted(PROVIDERS)}")
    if backend not in BACKENDS:
        raise ValueError(f"EDA_BACKEND phải là một trong {sorted(BACKENDS)}")
    top_k = int(_env("LC_TOP_K", "5"))
    max_iterations = int(_env("LC_MAX_ITER", "8"))
    if top_k < 1 or max_iterations < 1:
        raise ValueError("LC_TOP_K and LC_MAX_ITER must be positive")
    return LCSettings(
        llm_provider=provider,
        llm_model=_env("LLM_MODEL", "gpt-4o-mini"),
        llm_api_base=_env("LLM_API_BASE"),
        llm_api_key=_env("LLM_API_KEY") or _env("OPENAI_API_KEY"),
        top_k=top_k,
        max_iterations=max_iterations,
        eda_backend=backend,
    )
