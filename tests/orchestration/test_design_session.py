"""UI lifecycle uses actual Controller/tool dispatch with deterministic services."""
import asyncio
import json
from pathlib import Path
from queue import Empty
from threading import Event
import time
from types import SimpleNamespace

import pytest

from test_orchestrator import setup, validated, scripted_llm, REQ, PROPOSAL, FakeClient
from rag.orchestration.persistence import RunStore
from rag.orchestration.factory import resume_run
from rag.ui.design_session import DesignSession, Execution, RAG, PLAN, FULL, NO_PROFILE, local_runs, selected_run, redact
from rag.ui.design_views import progress, design, evaluation


def wait(ex):
    return ex.done.result(timeout=15)


def ui(tmp_path):
    c, pc = setup(tmp_path)
    d = DesignSession(c.settings, root=tmp_path)
    d.controller = c
    return d, c, pc


def test_plan_then_explicit_submit_preserves_payload_and_one_job(tmp_path):
    d, c, pc = ui(tmp_path)
    c.plan_only = c.state.plan_only = True
    c.save()
    llm = scripted_llm()
    llm._script = llm._script[:6] + [('finish_run', {})]
    state = wait(Execution(c, llm=llm))
    assert state.status == 'planned' and pc.submits == 0
    payload = c.state.parameters.copy()
    # This is exactly the UI's submit operation; only evaluation needs an LLM.
    llm = scripted_llm()
    llm._script = llm._script[-1:]
    state = wait(Execution(c, operation='submit', llm=llm))
    assert state.status == 'completed' and pc.submits == 1
    assert state.parameters == payload
    with pytest.raises(ValueError, match='đã chạy'):
        wait(Execution(c, operation='submit'))
    assert pc.submits == 1


def test_start_routing_calls_factory_with_plan_flag(monkeypatch, tmp_path):
    import rag.ui.design_session as module
    calls = []
    c, _ = setup(tmp_path)
    def create(*args, **kwargs):
        calls.append(kwargs)
        return c
    monkeypatch.setattr(module, 'create_run', create)
    monkeypatch.setattr(DesignSession, 'launch', lambda self: 'worker')
    for mode in (PLAN, FULL):
        d = DesignSession(c.settings, root=tmp_path)
        assert d.start('request', mode) == 'worker'
        assert calls[-1]['plan_only'] == (mode == PLAN)
        assert calls[-1]['platform_path'] is None
        assert calls[-1]['limits'].max_jobs == 1
    d = DesignSession(c.settings, root=tmp_path)
    with pytest.raises(ValueError): d.start('question', RAG)
    assert len(calls) == 2
    with pytest.raises(ValueError): d.start('SiN', FULL, 'invented')


def test_double_click_and_new_message_are_rejected_while_active(tmp_path):
    d, c, pc = ui(tmp_path)
    d.execution = SimpleNamespace(done=SimpleNamespace(done=lambda: False))
    with pytest.raises(ValueError, match='Đang có tác vụ'): d.launch(operation='submit')
    with pytest.raises(ValueError, match='đã có run'): d.start('another', FULL)
    assert pc.submits == 0


def test_disconnect_during_post_keeps_lock_until_receipt_then_resume_no_post(tmp_path):
    d, c, pc = ui(tmp_path)
    validated(c)
    entered, release = Event(), Event()
    original = pc.submit_job
    def slow_post(*a, **kw):
        entered.set()
        assert release.wait(12)
        return original(*a, **kw)
    pc.submit_job = slow_post
    ex = Execution(c)
    assert entered.wait(3)
    ex.stop()  # Same path as Stop and on_chat_end.
    time.sleep(.05)
    assert not ex.done.done()
    with pytest.raises(RuntimeError):
        with RunStore(c.store.folder).lock(): pass
    release.set()
    state = wait(ex)
    assert state.job_id == 'abc123456' and state.status == 'waiting'
    assert not pc.cancelled and pc.submits == 1
    c.stop_event.clear()
    llm = scripted_llm(); llm._script = llm._script[-1:]
    state = wait(Execution(c, llm=llm))
    assert state.status == 'completed' and pc.submits == 1


def test_explicit_cancel_confirms_remote_status_without_llm(tmp_path):
    d, c, pc = ui(tmp_path)
    validated(c)
    c.state.job_id = 'abc123456'; c.state.server = c.settings.eda_server_url
    c.state.job = {'status': 'running'}
    c.save()
    pc.cancel_job = lambda job_id: {'job_id': job_id, 'status': 'cancelling'}
    pc.get_job = lambda job_id: {'job_id': job_id, 'status': 'cancelled'}
    state = wait(Execution(c, operation='cancel'))
    assert state.status == 'cancelled' and pc.submits == 0


def test_needs_input_answer_updates_same_run_and_keeps_plan_mode(tmp_path):
    d, c, pc = ui(tmp_path)
    c.state.status = 'needs_input'; c.state.questions = ['material?']
    c.state.plan_only = c.plan_only = True
    c.save()
    run_id = c.state.run_id
    llm = scripted_llm(); llm._script = llm._script[:6] + [('finish_run', {})]
    state = wait(Execution(c, answer='SOI exploratory', llm=llm))
    assert state.run_id == run_id and 'SOI exploratory' in state.request
    assert state.status == 'planned' and pc.submits == 0
    assert resume_run(c.settings, c.store.folder).plan_only
    # A CLI-style explicit override must persist, so a later UI resume can poll its job.
    c.plan_only = False
    llm = scripted_llm(); llm._script = llm._script[-1:]
    state = wait(Execution(c, llm=llm))
    assert state.status == 'completed' and not state.plan_only and pc.submits == 1


def test_safe_run_inventory_rejects_path_traversal_and_symlink(tmp_path):
    d, c, _ = ui(tmp_path)
    (tmp_path / 'linked').symlink_to(c.store.folder, target_is_directory=True)
    assert list(local_runs(tmp_path)) == [c.store.folder.name]
    assert selected_run(tmp_path, c.store.folder.name) == c.store.folder
    for name in ('../outside', str(c.store.folder), 'linked', ''):
        with pytest.raises(ValueError): selected_run(tmp_path, name)


def test_errors_views_and_exports_are_checkpoint_based_and_redacted(tmp_path, monkeypatch):
    d, c, pc = ui(tmp_path)
    validated(c)
    secret = 'never-show-this-token'
    monkeypatch.setenv('EDA_API_TOKEN', secret)
    c.state.errors.append(f'HTTP 429 {secret}')
    c.save()
    from rag.orchestration.reporting import write_report
    write_report(c.store, c.state)
    # Out-of-root paths must not become files served by the UI.
    outside = tmp_path / 'private.png'; outside.write_bytes(b'private')
    c.state.local_artifacts.append(str(outside)); c.save()
    files = dict(d.downloads())
    assert not any(secret.encode() in data for data in files.values())
    assert 'private.png' not in files
    decoded = json.loads(files['state.json'])
    assert decoded['parameters'] == c.state.parameters
    assert 'mmi_length_um' in design(decoded) and 'proposed' in design(decoded)
    event = {'action': 'validation_failed', 'state': decoded, 'error': 'ports exceed width'}
    assert progress(event)[2] == 'ports exceed width'
    assert secret not in redact(c.state.errors[-1])


@pytest.mark.parametrize('message', ['HTTP 429 quota exceeded', 'Gemini request timeout', 'PC connection timeout'])
def test_service_errors_have_run_id_and_no_fake_completion(tmp_path, message):
    d, c, pc = ui(tmp_path)
    validated(c)
    pc.health = lambda: (_ for _ in ()).throw(RuntimeError(message))
    state = wait(Execution(c))
    assert state.status == 'failed' and state.run_id
    assert any(message in error for error in state.errors)
    assert pc.submits == 0


def test_progress_events_include_saved_evidence_metrics_and_real_job_status(tmp_path):
    d, c, pc = ui(tmp_path)
    ex = Execution(c, llm=scripted_llm())
    state = wait(ex)
    events = []
    while not ex.events.empty(): events.append(ex.events.get_nowait())
    views = [progress(e) for e in events]
    assert any(e['action'] == 'job_updated' and e['status'] == 'succeeded' for e in events)
    assert any(v and 'reference.pdf' in v[2] for v in views)
    assert '0.0877' in evaluation(state.model_dump())  # -10log10(.98), actual computation.
    assert all(e.get('state', {}).get('run_id') == state.run_id for e in events)


def test_real_llm_failure_path_is_saved_with_no_simulation(tmp_path):
    d, c, pc = ui(tmp_path)
    llm = scripted_llm()
    async def unavailable(*a, **kw): raise RuntimeError('HTTP 429 Gemini quota exhausted')
    object.__setattr__(llm, 'achat', unavailable)
    state = wait(Execution(c, llm=llm))
    assert state.status == 'failed' and not state.job_id
    assert any('429' in x for x in state.errors)
    assert pc.submits == 0


def test_ui_stop_cancels_real_workflow_without_waiting_for_llm_deadline(tmp_path):
    d, c, pc = ui(tmp_path)
    entered, cancelled = Event(), Event()
    llm = scripted_llm()
    async def stalled(*a, **kw):
        entered.set()
        try: await asyncio.sleep(100)
        finally: cancelled.set()
    object.__setattr__(llm, 'achat', stalled)
    ex = Execution(c, llm=llm)
    assert entered.wait(3)
    ex.stop()
    state = wait(ex)
    assert cancelled.is_set() and not state.job_id and pc.submits == 0
    # File lock is released only after workflow/I/O cleanup.
    with c.store.lock(): pass


def test_completed_job_ignores_old_cancel_button(tmp_path):
    d, c, pc = ui(tmp_path)
    c.state.status = 'completed'; c.state.job = {'status': 'succeeded'}
    c.save()
    with pytest.raises(ValueError, match='đã kết thúc'): wait(Execution(c, operation='cancel'))
    assert c.store.load().status == 'completed' and not pc.cancelled


def test_downloaded_png_and_json_are_from_saved_run_only(tmp_path):
    d, c, pc = ui(tmp_path)
    validated(c)
    asyncio.run(c.simulate_step())
    png = Path(c.state.artifact_dir) / 'result.png'
    png.write_bytes(b'png-fixture')
    c.state.local_artifacts.append(str(png)); c.save()
    files = dict(d.downloads())
    assert files['result.png'] == b'png-fixture'
    assert json.loads(files['mmi_2x2_results.json'])['parameters'] == c.state.parameters


def test_event_listener_runs_in_worker_and_contains_no_internal_reasoning(tmp_path):
    d, c, pc = ui(tmp_path)
    validated(c)
    llm = scripted_llm(); llm._script = llm._script[-1:]
    ex = Execution(c, llm=llm)
    state = wait(ex)
    assert state.status == 'completed' and state.evaluation is not None
    events = []
    while not ex.events.empty(): events.append(ex.events.get_nowait())
    assert all('reasoning' not in e and 'messages' not in e for e in events)


def test_stop_during_uncertain_post_does_not_allow_resubmit(tmp_path):
    d, c, pc = ui(tmp_path)
    validated(c)
    entered, release = Event(), Event()
    def uncertain(*a, **kw):
        pc.submits += 1
        entered.set()
        assert release.wait(10)
        raise TimeoutError('POST outcome unknown')
    pc.submit_job = uncertain
    ex = Execution(c)
    assert entered.wait(3)
    ex.stop(); release.set()
    state = wait(ex)
    assert state.status == 'submission_unknown' and state.job_id is None
    c.stop_event.clear()
    state = wait(Execution(c))
    assert state.status == 'submission_unknown' and pc.submits == 1


def test_stop_during_supervisor_tool_post_drains_worker_under_lock(tmp_path):
    d, c, pc = ui(tmp_path)
    entered, release = Event(), Event()
    original = pc.submit_job
    def slow_post(*a, **kw):
        entered.set()
        assert release.wait(10)
        return original(*a, **kw)
    pc.submit_job = slow_post
    ex = Execution(c, llm=scripted_llm())
    assert entered.wait(3)
    ex.stop()
    time.sleep(.05)
    assert not ex.done.done()
    with pytest.raises(RuntimeError):
        with c.store.lock(): pass
    release.set()
    state = wait(ex)
    assert state.job_id == 'abc123456' and state.status == 'waiting'
    assert c.store.load().job_id == state.job_id and pc.submits == 1 and not pc.cancelled


def test_step_exception_is_redacted_before_chainlit_auto_renders_it(monkeypatch):
    from rag.ui.design_session import safe_step
    secret = 'provider-key-do-not-show'
    monkeypatch.setenv('LLM_API_KEY', secret)
    outputs = []
    class Step:
        async def __aenter__(self): return self
        async def __aexit__(self, kind, value, tb): outputs.append(str(value))
    async def run():
        async with safe_step(Step(), SimpleNamespace()):
            raise ValueError('HTTP 429 echoed key: ' + secret)
    with pytest.raises(RuntimeError, match='REDACTED'):
        asyncio.run(run())
    assert len(outputs) == 1 and secret not in outputs[0]


def test_query_remains_visible_after_retrieval_and_checkpoint_resume(tmp_path):
    from rag.ui.design_views import knowledge
    d, c, pc = ui(tmp_path)
    ex = Execution(c, llm=scripted_llm())
    state = wait(ex)
    assert state.status == 'completed'
    assert c.store.load().retrieval_queries == ['MMI full geometry']
    assert 'MMI full geometry' in knowledge(c.store.load().model_dump())
    assert 'MMI full geometry' in (c.store.folder / 'report.md').read_text()
    events = []
    while not ex.events.empty(): events.append(ex.events.get_nowait())
    final_knowledge = next(e for e in events if e['action'] == 'knowledge_finished')
    assert 'MMI full geometry' in progress(final_knowledge)[2]


def test_design_view_includes_validated_profile_and_fixed_parameters(tmp_path):
    from rag.ui.design_views import design
    d, c, pc = ui(tmp_path)
    validated(c)
    c.state.candidate.parameters.pop('core_index')
    c.state.candidate.origins.pop('core_index')
    c.state.profile = {'id': 'chosen-index', 'parameters': {'core_index': 2.85}}
    c.state.candidate.parameters.pop('wavelength_min_um')
    c.state.candidate.origins.pop('wavelength_min_um')
    rendered = design(c.state.model_dump())
    assert '| core_index | 2.85 | — | profile |' in rendered
    assert 'chosen-index' in rendered
    assert '| wavelength_min_um | 1.54 | µm | user |' in rendered
    assert '| mmi_length_um | 22.0 | µm | proposed |' in rendered
