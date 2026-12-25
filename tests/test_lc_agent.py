from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from rag.orchestration.knowledge_agent import ask, build_knowledge_agent, message_text
from rag.orchestration.tools import build_knowledge_tools


class ScriptedModel(BaseChatModel):
    """Model giả: trả lần lượt các AIMessage đã định sẵn, hỗ trợ bind_tools."""

    script: list = []
    seen: list = []
    index: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.seen.append(len(messages))
        msg = self.script[min(self.index, len(self.script) - 1)]
        self.index += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


class Box:
    sources = {"S1": {"file_name": "a.pdf", "chunk_index": 4, "chunk_id": "c1"}}

    def run(self, name, args):
        return "Tim thay 1 doan:\n\n[S1] a.pdf (chunk 4)\nLpi = 4 nr We^2 / (3 lambda)"


def make_model():
    return ScriptedModel(script=[
        AIMessage(content="", tool_calls=[{"name": "search_pic_knowledge", "args": {"query": "beat length"}, "id": "t1"}]),
        AIMessage(content="Lπ tỉ lệ với We² [S1]."),
        AIMessage(content="Lượt hai."),
    ], seen=[])


def test_agent_calls_tool_and_cites_sources():
    box = Box()
    agent = build_knowledge_agent(make_model(), build_knowledge_tools(box))
    out = ask(agent, "Beat length phụ thuộc gì?", toolbox=box)
    assert out["text"] == "Lπ tỉ lệ với We² [S1]."
    assert out["tool_calls"] == [{"name": "search_pic_knowledge", "args": {"query": "beat length"}}]
    assert out["cited"] == [{"ref": "S1", "file_name": "a.pdf", "chunk_index": 4, "chunk_id": "c1"}]


def test_agent_keeps_memory_per_thread_with_checkpointer():
    model = make_model()
    agent = build_knowledge_agent(model, build_knowledge_tools(Box()), checkpointer=InMemorySaver())
    ask(agent, "câu 1", thread_id="t")
    n_before = len(model.seen)
    ask(agent, "câu 2", thread_id="t")
    assert model.seen[n_before] > model.seen[0]  # lượt hai nhìn thấy lịch sử lượt một


def test_message_text_handles_blocks():
    assert message_text([{"type": "text", "text": "a"}, {"type": "image"}, "b"]) == "ab"
