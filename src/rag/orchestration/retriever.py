"""Retriever của LangChain bọc RetrievalFunnel (filter -> hybrid -> rerank)."""
from __future__ import annotations

from typing import Any

from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever

ABSTRACT_TAG = "content_scope:abstract_only"


def candidate_scope(candidate: Any) -> str:
    """'abstract_only' | 'full_text' | 'unknown'.

    Cần Candidate.tags (xem scripts/apply_lc_patches.py). Chưa vá thì trả 'unknown'.
    """
    tags = getattr(candidate, "tags", None)
    if tags is None:
        return "unknown"
    return "abstract_only" if ABSTRACT_TAG in tags else "full_text"


class FunnelRetriever(BaseRetriever):
    """Gọi funnel.search rồi đổi Candidate thành Document kèm metadata đủ để trích dẫn."""

    funnel: Any
    filters: Any = None  # rag.models.SearchFilters | None
    k: int = 5

    def _get_relevant_documents(self, query: str, *, run_manager: Any = None) -> list[Document]:
        result = self.funnel.search(query, filters=self.filters, final_top_k=self.k)
        return [
            Document(
                page_content=c.text,
                metadata={
                    "file_name": c.file_name,
                    "chunk_index": c.chunk_index,
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "hybrid_score": c.hybrid_score,
                    "rerank_score": c.rerank_score,
                    "content_scope": candidate_scope(c),
                },
            )
            for c in result.candidates
        ]


class NullRetriever(BaseRetriever):
    """Retriever rỗng, dùng để chạy vòng thiết kế offline (không cần Postgres/Qdrant)."""

    def _get_relevant_documents(self, query: str, *, run_manager: Any = None) -> list[Document]:
        return []
