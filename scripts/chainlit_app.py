"""Local Chainlit chat UI for the existing RAG pipeline."""

from __future__ import annotations

import asyncio
from functools import lru_cache

import chainlit as cl

from rag.config import load_settings
from rag.factory import build_funnel
from rag.generation.answer import build_llm, generate_answer
from rag.models import SearchFilters


@lru_cache(maxsize=1)
def get_runtime():
    settings = load_settings()
    return build_funnel(settings), build_llm(settings.llm_model)
    
@cl.data_layer
def disable_chainlit_persistence():
    return None

@cl.on_chat_start
async def on_chat_start() -> None:
    try:
        await asyncio.to_thread(get_runtime)
        cl.user_session.set("ready", True)
        await cl.Message(
            content="RAG đã sẵn sàng. Hãy nhập câu hỏi về Photonic IC."
        ).send()
    except Exception as exc:  # noqa: BLE001
        cl.user_session.set("ready", False)
        print(f"Chainlit startup failed: {type(exc).__name__}: {exc}")
        await cl.Message(
            content=(
                "Không khởi tạo được RAG. Hãy kiểm tra cấu hình `.env`, "
                "PostgreSQL, Qdrant và các API; xem lỗi chi tiết trong terminal."
            )
        ).send()


@cl.on_message
async def on_message(message: cl.Message) -> None:
    if not cl.user_session.get("ready"):
        await cl.Message(
            content="RAG chưa sẵn sàng; hãy khởi động lại ứng dụng sau khi sửa cấu hình."
        ).send()
        return

    question = message.content.strip()
    if not question:
        return

    try:
        funnel, llm = await asyncio.to_thread(get_runtime)

        async with cl.Step(
            name="Truy xuất tài liệu (filter → hybrid search → rerank)",
            type="tool",
        ) as step:
            result = await asyncio.to_thread(
                funnel.search, question, filters=SearchFilters()
            )
            stats = result.stats
            timings = stats.timings_ms
            step.output = (
                f"Hybrid search tìm được **{stats.hybrid_hits}** đoạn; "
                f"rerank {'đã chạy' if stats.reranked else 'không chạy'}, "
                f"trả về **{stats.returned}** đoạn.\n\n"
                "Thời gian: "
                f"filter {timings.get('filter', 0):.0f} ms · "
                f"hybrid {timings.get('hybrid', 0):.0f} ms · "
                f"rerank {timings.get('rerank', 0):.0f} ms"
            )

        async with cl.Step(name="Tạo câu trả lời từ các đoạn nguồn", type="llm") as step:
            answer = await asyncio.to_thread(
                generate_answer, llm, question, result.candidates
            )
            step.output = (
                f"Hoàn tất câu trả lời, dùng {len(result.candidates)} đoạn nguồn."
            )

        sources = "\n".join(
            f"[{i}] `{candidate.file_name}` — chunk {candidate.chunk_index}"
            for i, candidate in enumerate(result.candidates, start=1)
        )
        if not sources:
            sources = "Không tìm thấy đoạn nguồn phù hợp."

        content = (
            f"{answer}\n\n---\n**Nguồn truy xuất**\n{sources}\n\n"
            f"_Đã xếp hạng {stats.hybrid_hits} đoạn; "
            f"rerank: {'đã chạy' if stats.reranked else 'không chạy'}._"
        )
        await cl.Message(content=content).send()
    except Exception as exc:  # noqa: BLE001
        print(f"Chainlit query failed: {type(exc).__name__}: {exc}")
        await cl.Message(
            content=(
                f"Truy vấn gặp lỗi `{type(exc).__name__}`. "
                "Xem chi tiết trong terminal rồi thử lại."
            )
        ).send()
