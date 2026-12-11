"""Ba cấu hình so sánh, đều dùng hệ thống RAG có sẵn qua rag_tool.py.
Chữ ký: fn(question, topic_id=None) -> {"answer", "retrieved", "cited", ...}
"""
from rag_tool import answer_with, llm_only

SYSTEMS = {
    "llm_only": lambda q, topic=None: llm_only(q),
    "rag_basic": lambda q, topic=None: answer_with("dense", q, topic),
    "rag_hybrid_rerank": lambda q, topic=None: answer_with("hybrid_rerank", q, topic),
}
