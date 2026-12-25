"""Lớp LangChain/LangGraph đặt trên pipeline RAG hiện có.

Nguyên tắc: bọc, không thay thế. Funnel (filter -> hybrid -> rerank), Qdrant,
PostgreSQL và ingestion giữ nguyên; package này chỉ thêm retriever, tool, agent
tri thức và vòng kín thiết kế MMI.
"""
