from types import SimpleNamespace
<<<<<<< HEAD

from langchain_core.documents import Document

from rag.lc.design_graph import DesignAdvice, build_design_graph, run_design, save_run
from rag.lc.eda.constraints import FabConstraints
from rag.lc.eda.simulators import SyntheticMMISimulator
from rag.lc.eda.spec import DesignSpec
from rag.lc.retriever import NullRetriever
=======
import pytest

@pytest.fixture(autouse=True)
def native_method(monkeypatch):
    monkeypatch.setenv("LC_STRUCTURED_METHOD", "native")


from langchain_core.documents import Document

from rag.orchestration.design_graph import DesignAdvice, build_design_graph, run_design, save_run
from rag.orchestration.eda.constraints import FabConstraints
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.eda.optimizer import OptimizerConfig
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.retriever import NullRetriever
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2


def run(sim=None, spec=None, retriever=None, llm=None, **kw):
    g = build_design_graph(retriever=retriever or NullRetriever(), simulator=sim or SyntheticMMISimulator(),
<<<<<<< HEAD
                           llm=llm, **kw)
=======
                           llm=llm, optimizer=OptimizerConfig(method="random", seed=kw.get("seed", 0)), **kw)
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2
    return run_design(g, spec or DesignSpec(), recursion_limit=80)


def test_offline_loop_converges_and_reports():
    s = run(max_iterations=8)
    assert s["status"] == "passed" and s["best"]["evaluation"]["passed"]
    assert s["iteration"] == len(s["history"]) <= 8
    assert "synthetic" in s["report"] and "sign-off" in s["report"]
    assert any("Không truy xuất" in w for w in s["warnings"])


def test_loop_is_deterministic():
    a, b = run(seed=2), run(seed=2)
    assert [h["params"] for h in a["history"]] == [h["params"] for h in b["history"]]


def test_exhausted_when_spec_unreachable():
    s = run(spec=DesignSpec(max_excess_loss_db=0.01, max_imbalance_db=0.01), max_iterations=3)
    assert s["status"] == "exhausted" and len(s["history"]) == 3


def test_constraint_violations_stop_loop_without_simulating():
    class Boom:
        name = "boom"

        def simulate(self, p):
            raise AssertionError("không được mô phỏng ứng viên vi phạm ràng buộc")

    s = run(sim=Boom(), constraints=FabConstraints(min_port_gap_um=5.0), max_iterations=8)
    assert s["status"] == "failed_constraints"
    assert all(h["status"] == "rejected" and h["violations"] for h in s["history"])


def test_simulator_failures_stop_after_two():
    class Down:
        name = "down"

        def simulate(self, p):
            return {"status": "failed", "metrics": None, "meta": {}, "error": "tailscale down"}

    s = run(sim=Down(), max_iterations=8)
    assert s["status"] == "simulator_error" and len(s["history"]) == 2
    assert s["best"] is None if "best" in s else True
    assert "Chưa có lượt mô phỏng hợp lệ" in s["report"]


def test_simulator_exception_is_caught():
    class Crash:
        name = "crash"

        def simulate(self, p):
            raise RuntimeError("license")

    s = run(sim=Crash())
    assert s["status"] == "simulator_error" and "license" in s["history"][0]["error"]


class Retr(NullRetriever):
    def _get_relevant_documents(self, query, *, run_manager=None):
        return [Document(page_content="MMI beat length " + query[:10],
                         metadata={"file_name": "a.pdf", "chunk_index": 1, "content_scope": "abstract_only"})]


class FakeLLM:
    def __init__(self, overrides):
        self.overrides = overrides

    def with_structured_output(self, schema):
        outer = self
        return SimpleNamespace(invoke=lambda msgs: DesignAdvice(
            bound_overrides=outer.overrides, risks=["nhạy với độ rộng"], rationale="r", used_evidence=["E1"]))

    def invoke(self, msgs):
        return SimpleNamespace(content="Tóm tắt thử.")


def test_llm_advice_only_narrows_bounds_and_evidence_is_deduped():
    s = run(retriever=Retr(), llm=FakeLLM({"mmi_length_um": [15.0, 25.0], "input_offset_um": [0.0, 99.0],
                                             "bogus": [1, 2], "output_offset_um": [5, 1]}))
    assert s["bounds"]["mmi_length_um"] == [15.0, 25.0]
    assert s["bounds"]["input_offset_um"][1] <= 0.7 * 1.5 + 0.1  # không mở rộng quá biên mặc định
    assert len(s["evidence"]) == 1 and s["evidence"][0]["scope"] == "abstract_only"
    assert any("không hợp lệ" in w for w in s["warnings"])
    assert "Tóm tắt thử." in s["report"] and "abstract_only" in s["report"]


def test_llm_failure_falls_back_to_defaults():
    class Bad(FakeLLM):
        def with_structured_output(self, schema):
            raise RuntimeError("no structured output")

        def invoke(self, msgs):
            raise RuntimeError("down")

    s = run(retriever=Retr(), llm=Bad({}))
    assert s["status"] == "passed" and s["advice"] == {}
    assert any("LLM cố vấn lỗi" in w for w in s["warnings"]) and "Không tạo được tóm tắt" in s["report"]


def test_retriever_error_becomes_warning():
    class Broken(NullRetriever):
        def _get_relevant_documents(self, query, *, run_manager=None):
            raise ConnectionError("qdrant down")

    s = run(retriever=Broken())
    assert s["status"] == "passed" and any("qdrant down" in w for w in s["warnings"])


def test_human_approval_interrupts_before_each_simulation(tmp_path):
<<<<<<< HEAD
    g = build_design_graph(retriever=NullRetriever(), simulator=SyntheticMMISimulator(), human_approval=True)
    cfg = {"configurable": {"thread_id": "t1"}, "recursion_limit": 80}
    from rag.lc.design_graph import initial_state
=======
    g = build_design_graph(retriever=NullRetriever(), simulator=SyntheticMMISimulator(), human_approval=True, optimizer=OptimizerConfig(method="random"))
    cfg = {"configurable": {"thread_id": "t1"}, "recursion_limit": 80}
    from rag.orchestration.design_graph import initial_state
>>>>>>> 6b690e51dbe26c239d6b3e1a7bdba83d7d0dc5f2

    g.invoke(initial_state(DesignSpec()), cfg)
    snap = g.get_state(cfg)
    assert snap.next == ("simulate",) and snap.values["candidate"] and not snap.values["history"]
    g.invoke(None, cfg)  # duyệt lượt 1
    assert len(g.get_state(cfg).values["history"]) == 1
    steps = 1
    while g.get_state(cfg).next and steps < 20:
        g.invoke(None, cfg)
        steps += 1
    final = g.get_state(cfg).values
    assert final["status"] == "passed" and final["report"]
    out = save_run(final, tmp_path)
    assert (out / "report.md").is_file() and (out / "history.json").is_file()
