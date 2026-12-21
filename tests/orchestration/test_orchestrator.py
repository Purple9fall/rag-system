"""Exercise real LlamaIndex tool dispatch with scripted model responses and fake services."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from llama_index.core.base.llms.types import ChatMessage, ChatResponse, ToolCallBlock
from llama_index.llms.openai_like import OpenAILike
from pydantic import PrivateAttr

from rag.orchestration.agents import SpecialistAgents, BudgetCallback, BudgetExceeded
from rag.orchestration.controller import Controller
from rag.orchestration.metrics import evaluate_mmi
from rag.orchestration.persistence import RunStore
from rag.orchestration.schemas import Candidate, Evidence, KnowledgeResult, Limits, Requirements
from rag.orchestration.tools.simulation import SimulationTool
from rag.orchestration.validation import validate_candidate


REQ = dict(platform="SOI", polarization="2D_Ez_ODD_Z", wavelength_min_um=1.54,
           wavelength_max_um=1.56, max_imbalance_db=0.2, max_excess_loss_db=1.0)
PARAMS = dict(mmi_length_um=22., mmi_width_um=4., wg_width_nm=500.,
              input_offset_um=0.7, output_offset_um=0.7, port_length_um=3.5,
              wavelength_min_um=1.54, wavelength_max_um=1.56, num_wavelengths=3,
              core_index=2.85, cladding_index=1.444, resolution=20, pml_um=1.,
              compute_transmission_matrix=True, save_plot=True)
PROPOSAL = dict(platform="SOI", polarization="2D_Ez_ODD_Z", parameters=PARAMS,
                origins={k: {"kind": "proposed", "explanation": "Exploratory test value"} for k in PARAMS},
                evidence_ids=["chunk:c1"], assumptions=["2D exploratory model"])


def result(balanced=True):
    return {"parameters": PARAMS, "spectra": {
        "wavelengths_um": [1.54, 1.55, 1.56],
        "T31": [0.49 if balanced else 0.14] * 3, "T41": [0.49 if balanced else 0.43] * 3,
        "T32": [0.49 if balanced else 0.43] * 3, "T42": [0.49 if balanced else 0.14] * 3}}


class ScriptedLLM(OpenAILike):
    _script: list = PrivateAttr(default_factory=list)
    _seen: list = PrivateAttr(default_factory=list)

    async def achat(self, messages, **kwargs):
        name, arguments = self._script.pop(0)
        self._seen.append(name)
        return ChatResponse(message=ChatMessage(role="assistant", blocks=[
            ToolCallBlock(tool_call_id=f"call_{len(self._seen)}", tool_name=name, tool_kwargs=arguments)]))


class FakeRetrieval:
    def __init__(self):
        self.calls = 0

    def search(self, query):
        self.calls += 1
        return [Evidence(evidence_id="chunk:c1", doc_id="d1", chunk_id="c1", chunk_index=0,
                         file_name="reference.pdf", text="A test-only full geometry reference.", content_scope="full_text")]


class FakeClient:
    def __init__(self):
        self.submits = 0
        self.fail_submit = False
        self.fail_poll = False
        self.polls = 0
        self.cancelled = False

    def __enter__(self): return self
    def __exit__(self, *args): pass
    def health(self): return {"meep_ready": True}
    def list_workflows(self): return [{"name": "meep_mmi_2x2"}]
    def submit_job(self, workflow, params, **kwargs):
        self.submits += 1
        if self.fail_submit: raise TimeoutError("POST timed out after server may have queued job")
        return {"job_id": "abc123456", "workflow": workflow, "params": params, "status": "queued"}
    def get_job(self, job_id):
        self.polls += 1
        if self.fail_poll: raise TimeoutError("GET timeout")
        return {"job_id": job_id, "workflow": "meep_mmi_2x2", "params": PARAMS,
                "created_at": "2026-12-14T02:00:00Z", "status": "succeeded", "result": result(),
                "artifacts": [{"filename": "mmi_2x2_results.json"}]}
    def download_artifact(self, job_id, filename, dest):
        path = Path(dest) / filename
        path.write_text(json.dumps(result()))
        return path
    def cancel_job(self, job_id):
        self.cancelled = True
        return {"job_id": job_id, "status": "cancelled"}


def setup(tmp_path):
    settings = SimpleNamespace(eda_server_url="http://pc.test:8002", eda_job_wait_timeout=1,
                               eda_job_poll_interval=0.01, eda_download_dir=str(tmp_path / "simulations"))
    store, state = RunStore.create(tmp_path, "Design and simulate MMI", limits=Limits(session_seconds=300))
    fake = FakeClient()
    c = Controller(settings, store, state, FakeRetrieval(), SimulationTool(settings, lambda: fake))
    return c, fake


def scripted_llm():
    llm = ScriptedLLM(model="test", api_key="test", is_chat_model=True, is_function_calling_model=True)
    llm._script = [
        ("record_requirements", {"requirements": REQ}),
        ("consult_knowledge_agent", {}),
        ("search_knowledge", {"query": "MMI full geometry"}),
        ("publish_result", {"result": {"summary": "Test evidence", "evidence_ids": ["chunk:c1"]}}),
        ("consult_design_agent", {}),
        ("publish_result", {"result": PROPOSAL}),
        ("run_simulation", {}),
        ("consult_evaluation_agent", {}),
        ("publish_result", {"result": {"explanation": "Sampled pass, 2D exploratory only."}}),
    ]
    return llm


def test_real_multi_agent_dispatch_end_to_end(tmp_path):
    c, pc = setup(tmp_path)
    llm = scripted_llm()
    with c.store.lock():
        state = asyncio.run(c.run(llm=llm))
    assert state.status == "completed", state.errors
    assert pc.submits == 1
    assert state.evaluation["design_verdict"] == "sampled_pass_exploratory_only"
    assert state.evidence[0].chunk_id == "c1"
    assert state.local_artifacts
    assert c.store.load().job_id == state.job_id
    report = (c.store.folder / "report.md").read_text()
    assert state.job_id in report and "0.49" in report
    assert not llm._script


def validated(c):
    c.state.requirements = Requirements(**REQ)
    c.state.evidence = FakeRetrieval().search("test")
    c.state.knowledge = KnowledgeResult(summary="test", evidence_ids=["chunk:c1"])
    c.state.candidate = Candidate(**PROPOSAL)
    c.state.parameters = validate_candidate(c.state, c.state.candidate)
    c.state.status = "validated"
    c.save()


def test_poll_failure_resume_does_not_resubmit(tmp_path):
    c, pc = setup(tmp_path)
    validated(c)
    pc.fail_poll = True
    with pytest.raises(TimeoutError):
        asyncio.run(c.simulate_step())
    assert c.state.job_id and c.state.status == "waiting"
    pc.fail_poll = False
    c.state = c.store.load()
    asyncio.run(c.simulate_step())
    assert pc.submits == 1 and c.state.status == "evaluating"


def test_uncertain_post_is_not_retried(tmp_path):
    c, pc = setup(tmp_path)
    validated(c)
    pc.fail_submit = True
    with pytest.raises(TimeoutError):
        asyncio.run(c.simulate_step())
    assert c.store.load().status == "submission_unknown"
    with pytest.raises(ValueError):
        asyncio.run(c.simulate_step())
    assert pc.submits == 1


@pytest.mark.parametrize("change", [
    {"geometry": "tapered"}, {"platform": "SiN"}, {"evidence_ids": ["invented"]},
    {"polarization": "TE"}, {"missing_fields": ["index"]},
])
def test_invalid_candidate_cannot_reach_solver(tmp_path, change):
    c, pc = setup(tmp_path)
    validated(c)
    candidate = Candidate(**{**PROPOSAL, **change})
    with pytest.raises(ValueError): validate_candidate(c.state, candidate)
    assert pc.submits == 0


def test_fixed_parameter_and_profile_are_enforced(tmp_path):
    c, _ = setup(tmp_path)
    validated(c)
    c.state.requirements.fixed_parameters["mmi_length_um"] = 30
    with pytest.raises(ValueError, match="fixed"):
        validate_candidate(c.state, c.state.candidate)
    c.state.requirements.fixed_parameters = {}
    c.state.profile = {"platform": "SOI", "polarization": "2D_Ez_ODD_Z", "parameters": {"core_index": 2.8}}
    with pytest.raises(ValueError, match="override"):
        validate_candidate(c.state, c.state.candidate)


def test_metrics_failure_density_and_invalid_values():
    req = Requirements(**REQ)
    assert evaluate_mmi(result(False), req)["design_verdict"] == "fail_on_sampled_points"
    data = result()
    data["parameters"] = {**PARAMS, "num_wavelengths": 21}
    assert evaluate_mmi(data, req)["design_verdict"] == "not_evaluated"
    data["spectra"]["T31"][0] = float("nan")
    assert evaluate_mmi(data, req)["simulation_validity"] == "invalid_or_incomplete"


def test_budget_callback_counts_and_blocks(tmp_path):
    from llama_index.core.callbacks.schema import CBEventType
    c, _ = setup(tmp_path)
    c.state.limits.max_llm_calls = 1
    callback = BudgetCallback(c)
    callback.on_event_start(CBEventType.LLM)
    with pytest.raises(BudgetExceeded): callback.on_event_start(CBEventType.LLM)
    assert c.store.load().llm_calls == 1


def test_plan_only_never_submits(tmp_path):
    c, pc = setup(tmp_path)
    c.plan_only = True
    llm = scripted_llm()
    llm._script = llm._script[:6] + [("finish_run", {})]
    # A finished planning run is terminal; even a tool-using model cannot submit it.
    state = asyncio.run(c.run(llm=llm))
    assert state.status == "planned"
    assert pc.submits == 0


def test_cross_process_style_lock(tmp_path):
    c, _ = setup(tmp_path)
    with c.store.lock():
        with pytest.raises(RuntimeError):
            with RunStore(c.store.folder).lock(): pass


def test_provider_signature_survives_llamaindex_roundtrip():
    from openai.types.chat import ChatCompletionMessage
    from llama_index.llms.openai.utils import from_openai_message, to_openai_message_dict
    from rag.orchestration.llm import preserve_tool_metadata
    original = ChatCompletionMessage.model_validate({"role": "assistant", "content": None,
        "tool_calls": [{"id": "call1", "type": "function",
                        "function": {"name": "echo", "arguments": '{"value":"test"}'},
                        "extra_content": {"google": {"thought_signature": "opaque-test-signature"}}}]})
    message = from_openai_message(original, ["text"])
    fixed = preserve_tool_metadata([message])[0]
    serialized = to_openai_message_dict(fixed)
    wire = json.loads(json.dumps(serialized, default=lambda x: x.model_dump()))
    assert wire["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "opaque-test-signature"
    assert message is not fixed  # Original in-memory history is untouched.


def test_missing_knowledge_stops_before_pc(tmp_path):
    c, pc = setup(tmp_path)
    llm = scripted_llm()
    llm._script[3] = ("publish_result", {"result": {"summary": "Insufficient design details",
                        "evidence_ids": ["chunk:c1"], "missing_fields": ["effective index source"]}})
    llm._script = llm._script[:6] + [("finish_run", {})]
    state = asyncio.run(c.run(llm=llm))
    assert state.status == "needs_input"
    assert state.questions == ["effective index source"]
    assert pc.submits == 0


def test_retrieval_timeout_is_service_error_not_empty_evidence(tmp_path):
    c, pc = setup(tmp_path)
    c.state.requirements = Requirements(**REQ)
    def unavailable(query): raise TimeoutError("rerank timeout")
    c.retrieval.search = unavailable
    with pytest.raises(TimeoutError): asyncio.run(c.retrieve("MMI"))
    assert c.state.status == "failed" and not c.state.evidence
    assert pc.submits == 0


def test_failed_job_and_artifact_download_have_distinct_statuses(tmp_path):
    c, pc = setup(tmp_path)
    validated(c)
    def download_failure(*args): raise TimeoutError("file transfer timeout")
    pc.download_artifact = download_failure
    asyncio.run(c.simulate_step())
    assert c.state.status == "evaluating" and c.state.job["status"] == "succeeded"
    assert c.state.artifact_errors
    assert pc.submits == 1


def test_simulation_cannot_run_before_validation_or_after_plan(tmp_path):
    c, pc = setup(tmp_path)
    with pytest.raises(ValueError): asyncio.run(c.simulate_step())
    validated(c)
    c.state.status = "planned"
    with pytest.raises(ValueError): asyncio.run(c.simulate_step())
    assert pc.submits == 0


def test_completed_resume_repairs_artifacts_without_llm_or_resubmit(tmp_path):
    c, pc = setup(tmp_path)
    validated(c)
    asyncio.run(c.simulate_step())
    before = pc.submits
    c.state.status = "completed"
    c.state.explanation = "Existing explanation"
    c.state.artifact_errors = ["Retry this file"]
    c.state.deadline = "2020-01-01T00:00:00+00:00"
    asyncio.run(c.run())
    assert c.state.status == "completed"
    assert c.state.explanation == "Existing explanation"
    assert not c.state.artifact_errors
    assert pc.submits == before


def test_resume_pending_cancel_observes_same_job_without_llm(tmp_path):
    c, pc = setup(tmp_path)
    validated(c)
    c.state.job_id = "abc123456"
    c.state.server = c.settings.eda_server_url
    c.state.status = "cancelling"
    pc.get_job = lambda job_id: {"job_id": job_id, "status": "cancelled"}
    asyncio.run(c.run())
    assert c.state.status == "cancelled"
    assert pc.submits == 0


def test_completed_run_stays_completed_after_deadline(tmp_path):
    c, pc = setup(tmp_path)
    c.state.status = "completed"
    c.state.deadline = "2020-01-01T00:00:00+00:00"
    asyncio.run(c.run())
    assert c.store.load().status == "completed"
    assert pc.submits == 0


def test_agent_timeout_settings_disable_hidden_retry(monkeypatch):
    from rag.orchestration.agents import build_agent_llm
    monkeypatch.setenv("LLM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("DESIGN_LLM_TIMEOUT", "37")
    llm = build_agent_llm(SimpleNamespace(llm_model="test"))
    assert llm.timeout == 37
    assert llm.max_retries == 0


def test_probe_timeout_reports_stage_without_solver(monkeypatch):
    from workflows.errors import WorkflowTimeoutError
    from rag.orchestration import agents

    class TimeoutAgent:
        def __init__(self, **kwargs): pass
        async def run(self, **kwargs):
            raise WorkflowTimeoutError("run_agent_step exceeded deadline")

    monkeypatch.setattr(agents, "FunctionAgent", TimeoutAgent)
    monkeypatch.setattr(agents, "build_agent_llm", lambda s: SimpleNamespace(timeout=45))
    monkeypatch.setenv("DESIGN_PROBE_TIMEOUT", "150")
    with pytest.raises(RuntimeError, match="first tool call; 0/2"):
        asyncio.run(agents.probe_llm(SimpleNamespace()))


def test_probe_requires_budget_for_both_requests(monkeypatch):
    from rag.orchestration import agents
    monkeypatch.setattr(agents, "build_agent_llm", lambda s: SimpleNamespace(timeout=120))
    monkeypatch.setenv("DESIGN_PROBE_TIMEOUT", "150")
    with pytest.raises(ValueError, match="at least"):
        asyncio.run(agents.probe_llm(SimpleNamespace()))


@pytest.mark.parametrize("value", ["nan", "inf", "-1", "0"])
def test_nonfinite_or_invalid_timeout_rejected(monkeypatch, value):
    from rag.orchestration.agents import positive_timeout
    monkeypatch.setenv("DESIGN_LLM_TIMEOUT", value)
    with pytest.raises(ValueError): positive_timeout("DESIGN_LLM_TIMEOUT", 45)


def test_api_timeout_is_reported_before_workflow_deadline(monkeypatch):
    import httpx
    from openai import APITimeoutError
    from rag.orchestration.llm import AgentLLM

    async def timed_out(self, messages, **kwargs):
        raise APITimeoutError(request=httpx.Request("POST", "https://example.test/chat/completions"))

    monkeypatch.setattr(OpenAILike, "achat", timed_out)
    llm = AgentLLM(model="test", api_key="test", timeout=45)
    with pytest.raises(TimeoutError, match="45.*no automatic retry"):
        asyncio.run(llm.achat([]))


def test_async_total_deadline_cancels_a_stalled_sdk_call(monkeypatch):
    from rag.orchestration.llm import AgentLLM
    cancelled = []

    async def stalled(self, messages, **kwargs):
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    monkeypatch.setattr(OpenAILike, "achat", stalled)
    llm = AgentLLM(model="test", api_key="test", timeout=0.01)
    with pytest.raises(TimeoutError, match="total request deadline"):
        asyncio.run(llm.achat([]))
    assert cancelled == [True]


def test_diagnostics_never_include_secret_key(monkeypatch):
    from rag.orchestration.agents import diagnose_llm
    secret = "secret-key-that-must-not-be-printed"
    monkeypatch.setenv("LLM_API_KEY", secret)
    monkeypatch.setenv("LLM_API_BASE", "https://generativelanguage.googleapis.com/v1beta/openai/")
    diagnostics = diagnose_llm(SimpleNamespace(llm_model="test"))
    assert secret not in json.dumps(diagnostics)
    assert diagnostics["revision"] == "agent-probe-total-deadline-v2"
    assert diagnostics["api_host"] == "generativelanguage.googleapis.com"


def test_design_service_error_stops_without_secondary_failed_state_error(tmp_path):
    c, pc = setup(tmp_path)
    llm = scripted_llm()
    original = llm.achat

    async def unavailable(messages, **kwargs):
        if len(llm._seen) >= 5:
            raise RuntimeError("Gemini HTTP 503")
        return await original(messages, **kwargs)

    object.__setattr__(llm, "achat", unavailable)
    with c.store.lock():
        state = asyncio.run(c.run(llm=llm))
    assert state.status == "failed"
    assert state.knowledge is not None and state.parameters is None
    assert state.errors == ["RuntimeError: Gemini HTTP 503"]
    assert pc.submits == 0
