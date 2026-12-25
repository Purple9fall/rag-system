from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from rag.solver_profiles import load_solver_profile


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _str(name: str, default: str) -> str:
    value = os.getenv(name)
    return default if value is None or value.strip() == "" else value.strip()


@dataclass(frozen=True)
class Settings:
    database_url: str
    qdrant_url: str
    qdrant_api_key: str | None
    qdrant_collection: str
    dense_model: str
    dense_dim: int
    sparse_model: str
    rerank_model: str
    enable_rerank: bool
    device: str | None
    embed_batch_size: int
    chunk_size: int
    chunk_overlap: int
    hybrid_top_k: int
    final_top_k: int
    llm_model: str
    default_language: str
    embedding_provider: str = "local"
    embedding_api_base: str | None = None
    embedding_api_key: str | None = None
    embedding_model: str = "BAAI/bge-m3"

    rerank_provider: str = "local"
    rerank_api_url: str | None = None
    rerank_api_key: str | None = None
    # --- Remote EDA server (MIT Meep/MPB; legacy Lumerical workflows optional) ---
    eda_server_url: str | None = None
    eda_api_token: str | None = None
    eda_request_timeout: float = 30.0
    eda_job_poll_interval: float = 2.0
    eda_job_wait_timeout: float = 1800.0
    eda_download_dir: str = "data/processed/simulations"
    eda_target: str = "pc"


def load_settings() -> Settings:
    load_dotenv()
    solver = load_solver_profile()
    embedding_provider = _str("EMBEDDING_PROVIDER", "local").lower()
    embedding_api_base = os.getenv("EMBEDDING_API_BASE", "").strip() or None
    embedding_api_key = os.getenv("EMBEDDING_API_KEY", "").strip() or None
    rerank_provider = _str("RERANK_PROVIDER", "local").lower()
    rerank_api_url = os.getenv("RERANK_API_URL", "").strip() or None
    rerank_api_key = os.getenv("RERANK_API_KEY", "").strip() or None

    if embedding_provider not in {"local", "api"}:
        raise ValueError("EMBEDDING_PROVIDER must be 'local' or 'api'")
    if embedding_provider == "api" and not (embedding_api_base and embedding_api_key):
        raise ValueError(
            "API embedding requires EMBEDDING_API_BASE and EMBEDDING_API_KEY"
        )
    if rerank_provider not in {"local", "api"}:
        raise ValueError("RERANK_PROVIDER must be 'local' or 'api'")
    if (
        _bool("ENABLE_RERANK", True)
        and rerank_provider == "api"
        and not (rerank_api_url and rerank_api_key)
    ):
        raise ValueError("API reranking requires RERANK_API_URL and RERANK_API_KEY")

    return Settings(
        database_url=_str("DATABASE_URL", "postgresql://rag:rag@localhost:5432/rag"),
        qdrant_url=_str("QDRANT_URL", "http://localhost:6333"),
        qdrant_api_key=os.getenv("QDRANT_API_KEY") or None,
        qdrant_collection=_str("QDRANT_COLLECTION", "rag_chunks"),
        dense_model=_str("DENSE_MODEL", "BAAI/bge-m3"),
        dense_dim=int(_str("DENSE_DIM", "1024")),
        sparse_model=_str("SPARSE_MODEL", "Qdrant/bm25"),
        rerank_model=_str("RERANK_MODEL", "BAAI/bge-reranker-v2-m3"),
        enable_rerank=_bool("ENABLE_RERANK", True),
        device=os.getenv("DEVICE") or None,
        embed_batch_size=int(_str("EMBED_BATCH_SIZE", "16")),
        chunk_size=int(_str("CHUNK_SIZE", "512")),
        chunk_overlap=int(_str("CHUNK_OVERLAP", "64")),
        hybrid_top_k=int(_str("HYBRID_TOP_K", "50")),
        final_top_k=int(_str("FINAL_TOP_K", "50")),
        llm_model=_str("LLM_MODEL", "gpt-4o-mini"),
        default_language=_str("DEFAULT_LANGUAGE", "vi"),
        eda_server_url=solver.url,
        eda_api_token=solver.token,
        eda_target=solver.target,
        eda_request_timeout=float(_str("EDA_REQUEST_TIMEOUT", "30")),
        eda_job_poll_interval=float(_str("EDA_JOB_POLL_INTERVAL", "2.0")),
        eda_job_wait_timeout=float(_str("EDA_JOB_WAIT_TIMEOUT", "1800")),
        eda_download_dir=_str("EDA_DOWNLOAD_DIR", "data/processed/simulations"),
        embedding_provider=embedding_provider,
        embedding_api_base=embedding_api_base,
        embedding_api_key=embedding_api_key,
        embedding_model=_str(
            "EMBEDDING_MODEL",
            _str("DENSE_MODEL", "BAAI/bge-m3"),
        ),

        rerank_provider=rerank_provider,
        rerank_api_url=rerank_api_url,
        rerank_api_key=rerank_api_key,
    )
