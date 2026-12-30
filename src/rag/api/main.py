from __future__ import annotations
from datetime import datetime
from functools import lru_cache

from typing import Any, Literal
from ..integrations.lumerical_tools import build_eda_client
from pydantic import BaseModel, Field

from ..config import load_settings
from ..factory import build_funnel
from ..generation.answer import build_llm, generate_answer
from ..models import SearchFilters
import json
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from ..wafer.api import router as wafer_router, get_service
from ..wafer.preprocessing.images import decode_image
app = FastAPI(title="RAG API", version="0.1.0")
app.include_router(wafer_router, prefix="/api")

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

@app.post("/api/wafer/ask")
async def wafer_ask(
    file: UploadFile = File(...),
    question: str = Form(...),
    top_k: int | None = Form(default=None),
):
    """
    Analyze wafer image, retrieve related technical documents,
    and generate an answer grounded in both sources.
    """
    try:
        # 1. Decode uploaded image
        image_data = await file.read()
        image = decode_image(image_data)

        # 2. Run wafer inference
        prediction = get_service().predict(
            image,
            file.filename or "uploaded-image",
        )

        # Không có bounding box: trả lời ngay, không truy xuất và không gọi LLM.
        if not prediction["regions"]:
            return {
                "prediction": prediction,
                "answer": prediction["message"],
                "stats": {},
                "sources": [],
            }

        # 3. Build structured wafer context
        # Build complete wafer inference context
        prediction_context = {
            "image_id": prediction["image_id"],
            "status": prediction["status"],
            "image_anomaly_score": prediction["image_anomaly_score"],
            "regions": prediction["regions"],
            "message": prediction["message"],
        }

        extra_context = json.dumps(
            prediction_context,
            ensure_ascii=False,
            indent=2,
        )

# Debug: verify inference context before sending to LLM
        print("\n===== WAFER CONTEXT SENT TO LLM =====")
        print(extra_context)
        print("=====================================\n")

        # 4. Add detected defect labels to retrieval query
        defect_names = sorted({
            region["defect_name"]
            for region in prediction["regions"]
            if region["defect_type"] != "unknown"
        })

        retrieval_query = question

        if defect_names:
            retrieval_query += (
                "\nWafer defect types: "
                + ", ".join(defect_names)
            )

        # 5. Retrieve relevant technical documents
        retrieval_result = _funnel().search(
            retrieval_query,
            final_top_k=top_k,
        )

        # 6. Generate answer using documents + wafer result
        answer = generate_answer(
            _llm(),
            question,
            retrieval_result.candidates,
            extra_context=extra_context,
        )

        # 7. Return combined result
        return {
            "prediction": prediction,
            "answer": answer,
            "stats": {
                "candidate_docs": retrieval_result.stats.candidate_docs,
                "hybrid_hits": retrieval_result.stats.hybrid_hits,
                "returned": retrieval_result.stats.returned,
                "reranked": retrieval_result.stats.reranked,
                "timings_ms": {
                    k: round(v, 1)
                    for k, v in retrieval_result.stats.timings_ms.items()
                },
            },
            "sources": [
                {
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "file_name": c.file_name,
                    "text": c.text,
                    "hybrid_score": c.hybrid_score,
                    "rerank_score": c.rerank_score,
                }
                for c in retrieval_result.candidates
            ],
        }

    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
