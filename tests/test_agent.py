from types import SimpleNamespace

from rag.agent.agent import RagAgent
from rag.agent.tools import ToolBox
from rag.models import Candidate, FunnelResult, FunnelStats


class FakeFunnel:
    def __init__(self, candidates=None, candidate_docs=None):
        self.candidates = candidates if candidates is not None else []
        self.candidate_docs = candidate_docs
        self.calls = []

    def search(self, query, filters=None, final_top_k=None):
        self.calls.append((query, filters.tags, filters.file_types, final_top_k))
        stats = FunnelStats(self.candidate_docs, len(self.candidates), len(self.candidates), True)
        return FunnelResult(self.candidates, stats)


class FakeCatalog:
    def list_documents(self, tag=None, file_type=None, limit=50):
        return [
            {"file_name": "a.pdf", "file_type": "pdf", "language": "en", "tags": ["papers"], "chunks": 12}
        ]

    def get_neighbors(self, chunk_id, window=1):
        return [
            {"chunk_index": 1, "text": "truoc", "file_name": "a.pdf"},
            {"chunk_index": 2, "text": "giua", "file_name": "a.pdf"},
        ]


class FakeMessage:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []

    def model_dump(self, exclude_none=True):
        data = {"role": "assistant"}
        if self.content is not None:
            data["content"] = self.content
        if self.tool_calls:
            data["tool_calls"] = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.function.name, "arguments": c.function.arguments},
                    "extra_content": {"google": {"thought_signature": "SIG"}},
                }
                for c in self.tool_calls
            ]
        return data


def tool_call(call_id, name, arguments):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=arguments))


class FakeClient:
    """Tra ve lan luot cac tin nhan da dinh san; luu lai moi request."""

    def __init__(self, scripted):
        self.scripted = list(scripted)
        self.requests = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        message = self.scripted.pop(0) if self.scripted else FakeMessage(content="het kich ban")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def make_agent(client, funnel=None, **kwargs):
    funnel = funnel or FakeFunnel([Candidate("c1", "d1", 22, 0.9, text="ket luan cua bai bao", file_name="a.pdf")])
    return RagAgent(client, "m", ToolBox(funnel, FakeCatalog()), **kwargs), funnel


def test_search_then_answer_with_citation_and_signature_roundtrip():
    client = FakeClient(
        [
            FakeMessage(tool_calls=[tool_call("t1", "search_documents", '{"query": "wafer", "tags": ["papers"], "top_k": 99}')]),
            FakeMessage(content="Bai bao ket luan nhu sau [S1]."),
        ]
    )
    agent, funnel = make_agent(client)
    answer = agent.ask("cau hoi")

    assert answer.text == "Bai bao ket luan nhu sau [S1]."
    assert [c["file_name"] for c in answer.cited] == ["a.pdf"]
    assert funnel.calls == [("wafer", ["papers"], None, 8)]  # top_k bi chan o 8
    second = client.requests[1]["messages"]
    assistant = next(m for m in second if m["role"] == "assistant")
    assert assistant["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "SIG"
    tool_msg = next(m for m in second if m["role"] == "tool")
    assert tool_msg["tool_call_id"] == "t1" and "[S1]" in tool_msg["content"]
    assert "temperature" not in client.requests[0]


def test_step_limit_forces_final_answer_without_tool_structure():
    looping = FakeMessage(tool_calls=[tool_call("t", "search_documents", '{"query": "x"}')])
    client = FakeClient([looping, looping, FakeMessage(content="tra loi cuoi [S1]")])
    agent, _ = make_agent(client, max_steps=2)
    answer = agent.ask("cau hoi")

    assert answer.hit_step_limit is True
    assert answer.text == "tra loi cuoi [S1]"
    last = client.requests[-1]
    assert "tools" not in last
    assert all(m["role"] in {"system", "user", "assistant"} for m in last["messages"])
    assert "ket luan cua bai bao" in last["messages"][-1]["content"]


def test_history_keeps_question_and_answer_but_not_tool_messages():
    client = FakeClient(
        [
            FakeMessage(tool_calls=[tool_call("t1", "list_documents", "{}")]),
            FakeMessage(content="co 1 tai lieu"),
            FakeMessage(content="cau tra loi thu hai"),
        ]
    )
    agent, _ = make_agent(client)
    agent.ask("kho co gi?")
    agent.ask("cau tiep theo")

    third = client.requests[2]["messages"]
    roles = [m["role"] for m in third]
    assert roles == ["system", "user", "assistant", "user"]
    assert third[1]["content"] == "kho co gi?" and third[2]["content"] == "co 1 tai lieu"

    agent.reset()
    assert agent.history == [] and agent.toolbox.sources == {}


def test_toolbox_handles_bad_inputs():
    box = ToolBox(FakeFunnel(candidate_docs=0), FakeCatalog())
    assert "khong ton tai" in box.run("nope", {})
    assert "Thieu" in box.run("search_documents", {})
    assert "khong khop" in box.run("search_documents", {"query": "x", "tags": ["zzz"]})
    assert "Khong co nguon" in box.run("read_context", {"ref": "S9"})
    assert "a.pdf" in box.run("list_documents", {})


def test_read_context_uses_registered_source():
    funnel = FakeFunnel([Candidate("c1", "d1", 2, 0.9, text="giua", file_name="a.pdf")])
    box = ToolBox(funnel, FakeCatalog())
    box.run("search_documents", {"query": "x"})
    out = box.run("read_context", {"ref": "[s1]", "window": 1})
    assert "truoc" in out and "giua" in out


def test_bad_json_arguments_do_not_crash():
    client = FakeClient(
        [
            FakeMessage(tool_calls=[tool_call("t1", "search_documents", "{khong phai json")]),
            FakeMessage(content="xong"),
        ]
    )
    agent, _ = make_agent(client)
    assert agent.ask("q").text == "xong"
