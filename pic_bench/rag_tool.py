"""Cầu nối tới hệ thống RAG có sẵn (src/rag). Dùng chung cho benchmark và agent.

Cần chạy trong venv đã `pip install -e .` ở gốc repo để import được rag, collection.
Mọi tài liệu được định danh bằng file_name (<sha256>.pdf|html), giống scripts/evaluate_rag.py,
vì doc_id UUID đổi mỗi lần ingest lại.
"""
from __future__ import annotations

import os
import re
import sys
from functools import lru_cache
from pathlib import Path

# Cho phép chạy mà không cần `pip install -e .`: thêm <gốc repo>/src vào đường dẫn import
_SRC = Path(__file__).resolve().parents[1] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from qdrant_client import models  # noqa: E402

from rag.config import load_settings  # noqa: E402
from rag.factory import build_funnel  # noqa: E402
from rag.generation.answer import build_llm, generate_answer  # noqa: E402
from rag.models import Candidate, SearchFilters  # noqa: E402
from rag.storage.vector import DENSE  # noqa: E402

K = 5
# RAG_SCOPE=all (mặc định): tìm trên toàn bộ kho. RAG_SCOPE=collection: chỉ tài liệu có tag collection/topic
# (chỉ đúng khi tài liệu được nạp bằng `ingest.py --collection`).
SCOPE = os.getenv("RAG_SCOPE", "all").lower()
CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@lru_cache(maxsize=1)
def _settings():
    return load_settings()


@lru_cache(maxsize=1)
def _funnel():
    return build_funnel(_settings())  # nạp model một lần


@lru_cache(maxsize=1)
def _llm():
    return build_llm(_settings().llm_model)


@lru_cache(maxsize=1)
def _collection_id() -> str:
    from collection.config_loader import load_collection
    return load_collection()["settings"]["collection_id"]


def _filters(topic_id: str | None) -> SearchFilters:
    if SCOPE != "collection":
        return SearchFilters()  # không lọc
    # Chỉ truyền MỘT tag. relational.py lọc bằng `tags && ...` (giao nhau = OR),
    # nên [collection_id, topic_id] khớp mọi tài liệu trong collection và bỏ qua topic.
    return SearchFilters(tags=[topic_id] if topic_id else [_collection_id()])


def _fill(hits: list[Candidate]) -> list[Candidate]:
    rows = _funnel().metadata.get_chunks([h.chunk_id for h in hits])
    out = []
    for h in hits:
        row = rows.get(h.chunk_id)
        if row:
            h.text, h.file_name = row["text"], row["file_name"]
            out.append(h)
    return out


def dense_search(question: str, topic_id: str | None = None, top_k: int = K) -> list[Candidate]:
    """RAG thông thường: chỉ dense vector, không sparse/RRF, không rerank."""
    f = _funnel()
    flt = _filters(topic_id)
    doc_ids = None if flt.is_empty() else f.metadata.filter_doc_ids(flt)
    if doc_ids is not None and not doc_ids:
        return []
    qv = f.encoder.encode_query(question)
    resp = f.vectors.client.query_points(
        collection_name=f.vectors.collection,
        query=qv.dense,
        using=DENSE,
        limit=top_k,
        query_filter=None if doc_ids is None else models.Filter(must=[
            models.FieldCondition(key="doc_id", match=models.MatchAny(any=doc_ids))]),
        with_payload=True,
    )
    hits = [
        Candidate(
            chunk_id=str(p.id),
            doc_id=str((p.payload or {}).get("doc_id", "")),
            chunk_index=int((p.payload or {}).get("chunk_index", 0)),
            hybrid_score=float(p.score),
        )
        for p in resp.points
    ]
    return _fill(hits)


def retrieve(mode: str, question: str, topic_id: str | None = None, k: int = K) -> list[Candidate]:
    if mode == "dense":
        return dense_search(question, topic_id, k)
    if mode == "hybrid_rerank":
        f = _funnel()
        if f.reranker is None:
            raise RuntimeError("ENABLE_RERANK=false trong .env: không thể chạy cấu hình Hybrid + Rerank")
        return f.search(question, filters=_filters(topic_id), final_top_k=k).candidates
    raise ValueError(f"mode không hợp lệ: {mode}")


def _unique(items):
    return list(dict.fromkeys(items))


def cited_files(answer: str, cands: list[Candidate]) -> list[str]:
    """Đổi [n] trong câu trả lời thành file_name. Chỉ số ngoài phạm vi -> '<invalid:n>' (tính là trích dẫn sai)."""
    out = []
    for group in CITE.findall(answer):
        for n in (int(x) for x in group.split(",")):
            out.append(cands[n - 1].file_name if 1 <= n <= len(cands) else f"<invalid:{n}>")
    return _unique(out)


def answer_with(mode: str, question: str, topic_id: str | None = None, k: int = K) -> dict:
    cands = retrieve(mode, question, topic_id, k)
    text = generate_answer(_llm(), question, cands)
    return {
        "answer": text,
        "retrieved": _unique(c.file_name for c in cands),
        "cited": cited_files(text, cands),
        "contexts": [c.text for c in cands],
    }


def llm_only(question: str) -> dict:
    """Baseline: cùng LLM với RAG (LLM_MODEL trong .env), không có ngữ cảnh."""
    text = _llm().complete(question).text.strip()
    return {"answer": text, "retrieved": [], "cited": [], "contexts": []}


def rag_answer(question: str, topic_id: str | None = None) -> str:
    """Dùng cho Knowledge Agent: câu trả lời kèm danh sách nguồn."""
    r = answer_with("hybrid_rerank", question, topic_id)
    sources = "\n".join(f"- {f}" for f in r["retrieved"])
    return f"{r['answer']}\n\nNguồn:\n{sources}"
