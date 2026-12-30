
from __future__ import annotations

import os
import json

from ..models import Candidate


PROMPT_TEMPLATE = """Bạn là trợ lý kỹ thuật chuyên về mạch tích hợp quang tử
(PIC) và phân tích lỗi wafer bán dẫn.

Bạn được cung cấp hai nguồn thông tin độc lập:

1. KẾT QUẢ PHÂN TÍCH TỪ MÔ HÌNH AI:
   Đây là kết quả inference thực tế từ hệ thống PatchCore và ResNet50.
   Nếu dữ liệu được cung cấp, bạn PHẢI sử dụng nó để phân tích.

2. TÀI LIỆU KỸ THUẬT:
   Đây là các đoạn tài liệu được truy xuất từ hệ thống RAG.
   Sử dụng chúng để giải thích các khái niệm và cơ sở kỹ thuật.

QUY TẮC:
- Không được nói rằng không có kết quả AI nếu phần dữ liệu inference
  bên dưới có chứa thông tin.
- Phải phân biệt kết quả AI và thông tin từ tài liệu.
- Gọi tên lỗi đúng theo trường defect_name, không tự đặt tên từ mã class.
- Không coi confidence của mô hình là xác suất chính xác tuyệt đối.
- Không khẳng định kết quả AI là kết luận kiểm định cuối cùng.
- Nếu tài liệu không có thông tin giải thích một defect,
  hãy nói rõ rằng chưa đủ cơ sở để kết luận.
- Trích dẫn tài liệu bằng số trong ngoặc vuông, ví dụ [1].
- Không tạo nguồn trích dẫn không tồn tại.

==============================
KẾT QUẢ PHÂN TÍCH WAFER
==============================

{extra_context}

==============================
TÀI LIỆU KỸ THUẬT RETRIEVED
==============================

{context}

==============================
CÂU HỎI
==============================

{question}

==============================
CÁCH TRẢ LỜI
==============================

1. Kết quả phát hiện từ mô hình AI.
2. Phân tích các vùng bất thường và defect classification.
3. Đối chiếu với kiến thức trong tài liệu.
4. Những điều chưa đủ dữ liệu để kết luận.

TRẢ LỜI:
"""


def build_prompt(
    question: str,
    candidates: list[Candidate],
    extra_context: str | dict | None = None,
) -> str:

    context = "\n\n".join(
        f"[{i}] ({c.file_name})\n{c.text}"
        for i, c in enumerate(candidates, start=1)
    )

    if not context:
        context = "Không tìm thấy tài liệu kỹ thuật phù hợp."

    if isinstance(extra_context, dict):
        extra_context = json.dumps(
            extra_context,
            ensure_ascii=False,
            indent=2,
        )

    if not extra_context:
        extra_context = "Không có dữ liệu phân tích wafer."

    return PROMPT_TEMPLATE.format(
        context=context,
        extra_context=extra_context,
        question=question,
    )


def build_llm(model: str):
    api_base = os.getenv("LLM_API_BASE", "").strip()

    api_key = (
        os.getenv("LLM_API_KEY", "").strip()
        or os.getenv("OPENAI_API_KEY", "").strip()
    )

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


def generate_answer(
    llm,
    question: str,
    candidates: list[Candidate],
    extra_context: str | dict | None = None,
) -> str:

    if not candidates and not extra_context:
        return (
            "Không tìm thấy tài liệu phù hợp "
            "và không có dữ liệu phân tích wafer."
        )

    prompt = build_prompt(
        question=question,
        candidates=candidates,
        extra_context=extra_context,
    )

    return llm.complete(prompt).text.strip()
