from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .tools import TOOL_SPECS, ToolBox

SYSTEM_PROMPT = """Bạn là trợ lý nghiên cứu trên kho tài liệu của người dùng. Bạn có 3 công cụ: search_documents, list_documents, read_context.

Cách làm việc:
1. Phân tích câu hỏi. Câu hỏi phức tạp thì tách thành các câu hỏi con và tìm riêng từng phần.
2. Dùng search_documents để lấy bằng chứng. Có thể gọi nhiều lần, đổi từ khóa hoặc viết lại truy vấn. Viết truy vấn bằng ngôn ngữ của tài liệu (tài liệu tiếng Anh thì truy vấn tiếng Anh), kể cả khi người dùng hỏi bằng tiếng Việt.
3. Nếu chưa biết kho có tài liệu nào, hoặc cần lọc theo tag hay loại file, gọi list_documents trước.
4. Nếu một đoạn bị cắt ngang hoặc thiếu ngữ cảnh, dùng read_context.
5. Dừng tìm khi đã đủ bằng chứng. Không tìm quá 4 lần cho một câu hỏi.
6. Chỉ trả lời dựa trên kết quả công cụ. Trích dẫn bằng mã nguồn trong ngoặc vuông, ví dụ [S1][S3]. Không bịa nguồn.
7. Nếu bằng chứng không đủ, nói rõ phần nào còn thiếu thay vì suy đoán.
8. Trả lời bằng ngôn ngữ mà người dùng đang dùng. Ngắn gọn, đi thẳng vào nội dung."""

CITE_RE = re.compile(r"\[(S\d+)\]")
MAX_EVIDENCE_CHARS = 12000


@dataclass
class ToolStep:
    name: str
    args: dict[str, Any]
    result: str
    seconds: float


@dataclass
class AgentAnswer:
    text: str
    cited: list[dict[str, Any]] = field(default_factory=list)
    steps: list[ToolStep] = field(default_factory=list)
    hit_step_limit: bool = False


def _parse_args(raw: str | None) -> dict[str, Any]:
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


class RagAgent:
    """Vong lap agent: LLM chon cong cu -> chay -> dua ket qua lai cho LLM -> lap den khi du.

    `client` la mot doi tuong kieu openai.OpenAI (chat.completions.create).
    Khong gui temperature/top_p vi cac model Gemini 3.5 tro len khong dung chung.
    """

    def __init__(
        self,
        client,
        model: str,
        toolbox: ToolBox,
        max_steps: int = 6,
        max_history_turns: int = 6,
        on_step: Callable[[ToolStep], None] | None = None,
    ):
        self.client = client
        self.model = model
        self.toolbox = toolbox
        self.max_steps = max_steps
        self.max_history_turns = max_history_turns
        self.on_step = on_step
        self.history: list[dict[str, str]] = []

    def reset(self) -> None:
        self.history.clear()
        self.toolbox.reset()

    def ask(self, question: str) -> AgentAnswer:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *self.history,
            {"role": "user", "content": question},
        ]
        steps: list[ToolStep] = []
        evidence: list[str] = []
        final_text: str | None = None
        hit_limit = False

        for _ in range(self.max_steps):
            response = self.client.chat.completions.create(
                model=self.model, messages=messages, tools=TOOL_SPECS
            )
            message = response.choices[0].message
            calls = getattr(message, "tool_calls", None) or []
            if not calls:
                final_text = (message.content or "").strip()
                break

            # Giu nguyen ca tin nhan (ke ca extra_content/thought_signature cua Gemini 3)
            messages.append(message.model_dump(exclude_none=True))
            for call in calls:
                args = _parse_args(call.function.arguments)
                started = time.perf_counter()
                result = self.toolbox.run(call.function.name, args)
                step = ToolStep(
                    call.function.name, args, result, time.perf_counter() - started
                )
                steps.append(step)
                evidence.append(f"## {step.name}({json.dumps(args, ensure_ascii=False)})\n{result}")
                if self.on_step:
                    self.on_step(step)
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result}
                )
        else:
            # Het luot: yeu cau tra loi tu bang chung da thu thap, khong dung cau truc tool
            hit_limit = True
            joined = "\n\n".join(evidence)[-MAX_EVIDENCE_CHARS:]
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    *self.history,
                    {
                        "role": "user",
                        "content": (
                            f"{question}\n\nĐã hết lượt tìm kiếm. Đây là bằng chứng đã thu thập:\n\n"
                            f"{joined}\n\nHãy trả lời dựa trên bằng chứng này, trích dẫn [S#]. "
                            "Nếu chưa đủ, nói rõ phần còn thiếu."
                        ),
                    },
                ],
            )
            final_text = (response.choices[0].message.content or "").strip()

        text = final_text or "Mô hình không trả về nội dung."
        cited: list[dict[str, Any]] = []
        for ref in dict.fromkeys(CITE_RE.findall(text)):
            source = self.toolbox.sources.get(ref)
            if source:
                cited.append({"ref": ref, **source})

        self.history.extend(
            [{"role": "user", "content": question}, {"role": "assistant", "content": text}]
        )
        self.history = self.history[-self.max_history_turns * 2 :]
        return AgentAnswer(text=text, cited=cited, steps=steps, hit_step_limit=hit_limit)
