from __future__ import annotations

from datetime import datetime
from functools import lru_cache

from typing import Any, Literal
from ..integrations.lumerical_tools import build_eda_client

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from ..config import load_settings
from ..factory import build_funnel
from ..generation.answer import build_llm, generate_answer
from ..models import SearchFilters

app = FastAPI(title="RAG API", version="0.1.0")


class FiltersIn(BaseModel):
    file_types: list[str] | None = None
    languages: list[str] | None = None
    tags: list[str] | None = None
    file_names: list[str] | None = None
    created_after: datetime | None = None
    created_before: datetime | None = None


class QueryIn(BaseModel):
    question: str
    filters: FiltersIn | None = None
    top_k: int | None = None
    generate: bool = True


@lru_cache(maxsize=1)
def _settings():
    return load_settings()


@lru_cache(maxsize=1)
def _funnel():
    return build_funnel(_settings())


@lru_cache(maxsize=1)
def _llm():
    return build_llm(_settings().llm_model)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/query")
def query(body: QueryIn) -> dict:
    filters = SearchFilters(**body.filters.model_dump()) if body.filters else None
    result = _funnel().search(body.question, filters=filters, final_top_k=body.top_k)
    answer = (
        generate_answer(_llm(), body.question, result.candidates)
        if body.generate
        else None
    )
    return {
        "answer": answer,
        "stats": {
            "candidate_docs": result.stats.candidate_docs,
            "hybrid_hits": result.stats.hybrid_hits,
            "returned": result.stats.returned,
            "reranked": result.stats.reranked,
            "timings_ms": {k: round(v, 1) for k, v in result.stats.timings_ms.items()},
        },
        "sources": [
            {
                "chunk_id": c.chunk_id,
                "doc_id": c.doc_id,
                "file_name": c.file_name,
                "chunk_index": c.chunk_index,
                "hybrid_score": c.hybrid_score,
                "rerank_score": c.rerank_score,
                "text": c.text,
            }
            for c in result.candidates
        ],
    }


class SimulateIn(BaseModel):
    workflow: Literal[
        "meep_mode_waveguide",
        "meep_fdtd_waveguide",
        "meep_mmi_coupler",
        "meep_mmi_2x2",
        "mode_waveguide",
        "silicon_waveguide",
    ]
    params: dict[str, Any] = Field(default_factory=dict)
    wait: bool = False


@app.get("/eda/health")
def eda_health() -> dict:
    try:
        with build_eda_client(_settings()) as client:
            return client.health()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/eda/simulate")
def eda_simulate(body: SimulateIn) -> dict:
    s = _settings()
    try:
        with build_eda_client(s) as client:
            if body.wait:
                return client.run_workflow(
                    body.workflow,
                    params=body.params,
                    poll_interval=s.eda_job_poll_interval,
                    timeout=s.eda_job_wait_timeout,
                )
            return client.submit_job(body.workflow, params=body.params)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/eda/jobs/{job_id}")
def eda_job_status(job_id: str) -> dict:
    try:
        with build_eda_client(_settings()) as client:
            return client.get_job(job_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
