from types import SimpleNamespace

<<<<<<< HEAD
from rag.lc.eda.simulators import SyntheticMMISimulator
from rag.lc.retriever import FunnelRetriever, NullRetriever, candidate_scope
from rag.lc.tools import build_eda_tools, build_knowledge_tools
=======
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.retriever import FunnelRetriever, NullRetriever, candidate_scope
from rag.orchestration.tools import build_eda_tools, build_knowledge_tools
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2


def cand(i, tags):
    return SimpleNamespace(text=f"text {i}", file_name=f"{i}.pdf", chunk_index=i, chunk_id=f"c{i}",
                           doc_id="d", hybrid_score=0.5, rerank_score=0.9, tags=tags)


class FakeFunnel:
    def __init__(self):
        self.calls = []

    def search(self, query, filters=None, final_top_k=None):
        self.calls.append((query, filters, final_top_k))
        return SimpleNamespace(candidates=[cand(1, ["x", "content_scope:abstract_only"]), cand(2, ["x"])])


def test_retriever_converts_candidates_and_scope():
    f = FakeFunnel()
    docs = FunnelRetriever(funnel=f, k=3).invoke("mmi")
    assert [d.metadata["content_scope"] for d in docs] == ["abstract_only", "full_text"]
    assert docs[0].page_content == "text 1" and docs[0].metadata["rerank_score"] == 0.9
    assert f.calls == [("mmi", None, 3)]
    assert candidate_scope(SimpleNamespace()) == "unknown"  # chưa vá Candidate.tags
    assert NullRetriever().invoke("x") == []


class FakeToolBox:
    sources = {"S1": {"file_name": "a.pdf", "chunk_index": 1, "chunk_id": "c1"}}

    def __init__(self):
        self.calls = []

    def run(self, name, args):
        self.calls.append((name, args))
        return f"ok {name}"


def test_knowledge_tools_delegate_to_toolbox():
    box = FakeToolBox()
    search, lst, read = build_knowledge_tools(box)
    assert search.invoke({"query": "mmi", "tags": ["mmi_coupler"]}) == "ok search_documents"
    lst.invoke({})
    read.invoke({"ref": "S1", "window": 2})
    assert box.calls[0] == ("search_documents", {"query": "mmi", "tags": ["mmi_coupler"], "top_k": 5})
    assert box.calls[2] == ("read_context", {"ref": "S1", "window": 2})
    assert {t.name for t in (search, lst, read)} == {"search_pic_knowledge", "list_pic_documents", "read_chunk_context"}


def test_eda_tools_estimate_simulate_and_reject():
    est, sim = build_eda_tools(SyntheticMMISimulator())
    out = est.invoke({"width_um": 4.0, "core_index": 2.85, "cladding_index": 1.444})
    assert abs(out["mmi_length_um"] - 21.63) < 0.05
    ok = sim.invoke({"mmi_length_um": 19.4, "input_offset_um": 0.76, "output_offset_um": 0.76})
    assert ok["status"] == "ok" and ok["evaluation"]["passed"] is True and "synthetic" in ok["simulator"]
    assert "spectrum" not in ok["metrics"]
    bad = sim.invoke({"mmi_length_um": 19.4, "input_offset_um": 0.02, "output_offset_um": 0.02})
    assert bad["status"] == "rejected" and bad["violations"]
