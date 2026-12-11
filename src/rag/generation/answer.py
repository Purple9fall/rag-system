from __future__ import annotations

import os
import re

from ..models import Candidate

PROMPT_TEMPLATE = """Bạn là trợ lý trả lời câu hỏi dựa trên tài liệu.
Chỉ dùng thông tin trong phần NGỮ CẢNH. Gắn citation [n] ngay sau từng nhận định kỹ thuật,
trong đó n phải là số nguồn được đánh dấu trong ngữ cảnh. Không tạo citation khác.
Nguồn có CONTENT_SCOPE=abstract_only chỉ hỗ trợ nội dung nêu trong abstract; không suy ra
thông số thiết kế, phương trình, quy trình hay kết quả không được nêu trong abstract.
Nếu ngữ cảnh không đủ để trả lời, hãy nói rõ là không đủ thông tin, không tự suy đoán.

NGỮ CẢNH:
{context}

CÂU HỎI: {question}

TRẢ LỜI:"""


def build_prompt(question: str, candidates: list[Candidate]) -> str:
    context = "\n\n".join(
        "\n".join([
            f"[{i}] TITLE: {c.source_title or c.file_name}",
            f"DOI: {c.doi or 'not available'}",
            f"URL: {c.source_url or 'not available'}",
            f"CONTENT_SCOPE: {c.content_scope}",
            f"FILE/CHUNK: {c.file_name} / {c.chunk_index}",
            f"EVIDENCE: {c.text}",
        ]) for i, c in enumerate(candidates, start=1)
    )
    return PROMPT_TEMPLATE.format(context=context, question=question)


def build_llm(model: str):
    """Tao LLM cho LlamaIndex.

    - Co LLM_API_BASE: dung bat ky dich vu tuong thich OpenAI
      (Groq, Gemini, Mistral, OpenRouter, GitHub Models...).
    - Khong co LLM_API_BASE: dung OpenAI chinh hang (can OPENAI_API_KEY).
    """
    api_base = os.getenv("LLM_API_BASE", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip() or os.getenv("OPENAI_API_KEY", "").strip()

    if api_base:
        if not api_key:
            raise RuntimeError("Thiếu LLM_API_KEY trong file .env")
        from llama_index.llms.openai_like import OpenAILike

        return OpenAILike(
            model=model,
            api_base=api_base,
            api_key=api_key,
            is_chat_model=True,
            context_window=32768,
            temperature=0.1,
            timeout=120,
        )

    from llama_index.llms.openai import OpenAI

    return OpenAI(model=model)


def generate_answer(llm, question: str, candidates: list[Candidate]) -> str:
    if not candidates:
        return "Không tìm thấy tài liệu phù hợp với câu hỏi và bộ lọc đã chọn."
    answer = llm.complete(build_prompt(question, candidates)).text.strip()
    cited = {int(number) for number in re.findall(r"\[(\d+)\]", answer)}
    invalid = sorted(number for number in cited if number < 1 or number > len(candidates))
    valid = sorted(number for number in cited if 1 <= number <= len(candidates))
    if valid:
        references = []
        for number in valid:
            candidate = candidates[number - 1]
            title = candidate.source_title or candidate.file_name
            details = [title]
            if candidate.doi:
                details.append(f"DOI: {candidate.doi}")
            if candidate.source_url:
                details.append(candidate.source_url)
            details.append(f"{candidate.content_scope}; chunk {candidate.chunk_index}")
            references.append(f"[{number}] " + " | ".join(details))
        answer += "\n\nNguồn được trích dẫn:\n" + "\n".join(references)
    else:
        answer += "\n\nLưu ý: câu trả lời không có citation dạng [n] để đối chiếu với nguồn truy xuất."
    if invalid:
        answer += "\nCảnh báo: citation không tồn tại trong ngữ cảnh: " + ", ".join(f"[{n}]" for n in invalid)
    return answer
