"""Independent web search answer for the Chainlit comparison view."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class WebSource:
    title: str
    url: str
    content: str


def search_web(question: str, *, max_results: int = 5) -> list[WebSource]:
    from tavily import TavilyClient

    api_key = os.getenv("TAVILY_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Thiếu TAVILY_API_KEY trong .env")
    response = TavilyClient(api_key=api_key).search(
        query=question,
        search_depth="basic",
        max_results=max_results,
        include_answer=False,
    )
    return [
        WebSource(
            title=item.get("title") or item["url"],
            url=item["url"],
            content=item.get("content", ""),
        )
        for item in response.get("results", [])
        if item.get("url") and item.get("content")
    ]


def generate_web_answer(llm, question: str, sources: list[WebSource]) -> str:
    if not sources:
        return "Không tìm thấy nguồn web phù hợp để trả lời."
    context = "\n\n".join(
        f"[W{i}] {source.title}\nURL: {source.url}\n{source.content[:1800]}"
        for i, source in enumerate(sources, 1)
    )
    prompt = (
        "Trả lời câu hỏi chỉ dựa trên các NGUỒN WEB sau. "
        "Trích dẫn [W1], [W2]... ngay sau mỗi kết luận được nguồn hỗ trợ. "
        "Chỉ nêu công thức hoặc thông số khi xuất hiện đầy đủ trong nguồn; "
        "nếu thiếu bằng chứng, hãy nói rõ.\n\n"
        f"NGUỒN WEB:\n{context}\n\nCÂU HỎI: {question}\n\n"
        "TRẢ LỜI BẰNG TIẾNG VIỆT:"
    )
    return llm.complete(prompt).text.strip()
