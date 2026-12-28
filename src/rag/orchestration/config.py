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
    anythingllm_workspace: str | None = None
    structured_method: str = "native"
    llm_timeout: float = 180.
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
    timeout=float(_env("LC_LLM_TIMEOUT", "180"))
    if not 0 < timeout < float("inf"): raise ValueError("LC_LLM_TIMEOUT must be finite and positive")
    return LCSettings(
        llm_provider=provider,
        llm_model=_env("LC_LLM_MODEL") or _env("LLM_MODEL", "gpt-4o-mini"),
        llm_api_base=_env("LC_LLM_API_BASE") or _env("LLM_API_BASE"),
        llm_api_key=(_env("LC_LLM_API_KEY") if "/api/v1/openai" in (_env("LC_LLM_API_BASE") or _env("LLM_API_BASE") or "")
                     else (_env("LC_LLM_API_KEY") or _env("LLM_API_KEY") or _env("OPENAI_API_KEY"))),
        anythingllm_workspace=_env("LC_ANYTHINGLLM_WORKSPACE"),
        llm_timeout=timeout,
        structured_method=_env("LC_STRUCTURED_METHOD", "native"),
        top_k=top_k,
        max_iterations=max_iterations,
        eda_backend=backend,
    )


AGENT_ROLES = ('requirements', 'research', 'design', 'review')


def load_agent_settings(role: str, base: LCSettings | None = None) -> LCSettings:
    """Resolve role overrides without forwarding credentials across providers."""
    from dataclasses import replace
    if role not in (*AGENT_ROLES, 'supervisor'):
        raise ValueError(f'Unknown agent role: {role}')
    base = base or load_lc_settings()
    prefix = 'AGENT_' + role.upper() + '_'
    provider = _env(prefix + 'PROVIDER') or ('deepseek' if role == 'supervisor' else None)
    endpoint = _env(prefix + 'API_BASE')
    # Missing provider/base inherits LC routing; a different endpoint needs its own key.
    inherit = provider in (None, 'local') and (endpoint is None or endpoint == base.llm_api_base)
    if provider == 'local' and endpoint is not None and endpoint != base.llm_api_base:
        inherit = False
    aliases = {'local': base.llm_provider, 'deepseek': 'openai_compatible',
               'openai': 'openai_compatible', 'openai_compatible': 'openai_compatible',
               'google_genai': 'google_genai'}
    resolved_provider = base.llm_provider if provider is None else aliases.get(provider)
    if resolved_provider not in PROVIDERS:
        raise ValueError(f'{prefix}PROVIDER is unsupported')
    defaults = {'deepseek': ('https://api.deepseek.com', 'DEEPSEEK_API_KEY'),
                'openai': ('https://api.openai.com/v1', 'OPENAI_API_KEY'),
                'google_genai': (None, 'GOOGLE_API_KEY')}
    default_base, key_variable = defaults.get(provider, (None, None))
    api_base = endpoint or (base.llm_api_base if inherit else default_base)
    key = _env(prefix + 'API_KEY') or (_env(key_variable) if key_variable else None)
    # The requested DeepSeek supervisor may reuse the configured Design credential,
    # only on the identical DeepSeek endpoint. Never inherit the local Qwen key.
    if not key and role == 'supervisor' and provider == 'deepseek':
        design_endpoint = _env('AGENT_DESIGN_API_BASE', 'https://api.deepseek.com')
        if _env('AGENT_DESIGN_PROVIDER') == 'deepseek' and design_endpoint.rstrip('/') == (api_base or '').rstrip('/'):
            key = _env('AGENT_DESIGN_API_KEY')
    if not key and inherit:
        key = base.llm_api_key
    model = _env(prefix + 'MODEL') or (base.llm_model if inherit else None)
    if not model and role == 'supervisor' and provider == 'deepseek':
        model = 'deepseek-flash'
    if not model:
        raise ValueError(f'Missing {prefix}MODEL')
    if not key:
        raise ValueError(f'Missing {prefix}API_KEY (or provider shared key)')
    if resolved_provider == 'openai_compatible' and not api_base:
        raise ValueError(f'Missing {prefix}API_BASE')
    workspace = _env(prefix + 'WORKSPACE') or (base.anythingllm_workspace if inherit else None)
    if not api_base or '/api/v1/openai' not in api_base:
        workspace = None
    timeout = float(_env(prefix + 'TIMEOUT', str(base.llm_timeout)))
    import math
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f'{prefix}TIMEOUT must be finite and positive')
    return replace(base, llm_provider=resolved_provider, llm_model=model,
                   llm_api_base=api_base, llm_api_key=key,
                   anythingllm_workspace=workspace, llm_timeout=timeout)
