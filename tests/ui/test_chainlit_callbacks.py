"""Optional UI integration tests with real Chainlit Message/Step serialization.

Install .[ui,dev] to run; only network emission/file transport is captured.
"""
import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

cl = pytest.importorskip('chainlit')
from chainlit.context import init_http_context
from chainlit.emitter import BaseChainlitEmitter
from rag.ui.design_session import DesignSession, Execution, RAG, PLAN


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    item = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(item)
    return item


helpers = module('ui_test_helpers', Path('tests/orchestration/test_orchestrator.py'))
app = module('chainlit_app_test', Path('scripts/chainlit_app.py'))


class Capture(BaseChainlitEmitter):
    def __init__(self, session):
        super().__init__(session)
        self.rows = []

    async def send_step(self, row): self.rows.append(json.loads(json.dumps(row)))
    async def update_step(self, row): self.rows.append(json.loads(json.dumps(row)))
    async def emit(self, event, data): self.rows.append({'event': event, 'data': data})
    async def send_element(self, element): self.rows.append({'element': element})


async def context(d, profile=PLAN):
    ctx = init_http_context()
    ctx.session.chat_profile = profile
    ctx.emitter = Capture(ctx.session)
    async def persist_file(**kwargs): return {'id': uuid4().hex}
    ctx.session.persist_file = persist_file
    cl.user_session.set('design_session', d)
    cl.user_session.set('operation_lock', asyncio.Lock())
    cl.user_session.set('cancel_pending', False)
    cl.user_session.set('design_options', {})
    return ctx.emitter


@pytest.mark.parametrize('case,expected', [
    ('missing', 'effective index source'), ('validation', 'unsupported_geometry'),
    ('quota', '429'), ('llm_timeout', 'Gemini request timeout'),
    ('pc_timeout', 'PC connection timeout'), ('artifact', 'Could not download'),
])
def test_actual_steps_and_messages_report_error_with_same_run_id(tmp_path, monkeypatch, case, expected):
    secret = 'not-a-real-key-never-render'
    monkeypatch.setenv('LLM_API_KEY', secret)
    c, pc = helpers.setup(tmp_path)
    d = DesignSession(c.settings, root=tmp_path)
    d.controller = c
    llm = helpers.scripted_llm()
    if case == 'missing':
        llm._script[3] = ('publish_result', {'result': {'summary': 'Missing design information',
            'evidence_ids': ['chunk:c1'], 'missing_fields': ['effective index source']}})
        llm._script = llm._script[:6] + [('finish_run', {})]
    elif case == 'validation':
        # Isolated invalid proposal followed by a stop; no solver tool is called.
        llm._script[5] = ('publish_result', {'result': {**helpers.PROPOSAL, 'geometry': 'tapered'}})
        llm._script = llm._script[:6] + [('finish_run', {})]
    elif case in ('quota', 'llm_timeout'):
        async def fail(*a, **kw):
            if case == 'quota': raise RuntimeError('HTTP 429 quota ' + secret)
            raise TimeoutError('Gemini request timeout ' + secret)
        object.__setattr__(llm, 'achat', fail)
    else:
        helpers.validated(c)
        llm._script = llm._script[-1:]
        if case == 'pc_timeout':
            def fail(): raise TimeoutError('PC connection timeout ' + secret)
            pc.health = fail
        else:
            def fail(*a, **kw): raise TimeoutError('artifact transfer timeout ' + secret)
            pc.download_artifact = fail

    async def run():
        emitter = await context(d)
        await app.watch(Execution(c, llm=llm))
        wire = json.dumps(emitter.rows, ensure_ascii=False)
        assert expected in wire
        assert c.state.run_id in wire
        assert secret not in wire
        if case != 'artifact':
            assert pc.submits == 0
        else:
            assert c.state.status == 'completed' and c.state.artifact_errors and pc.submits == 1
    asyncio.run(run())


def test_actual_rag_callback_never_constructs_orchestration(tmp_path, monkeypatch):
    c, pc = helpers.setup(tmp_path)
    d = DesignSession(c.settings, root=tmp_path)
    def forbidden(*a, **kw): pytest.fail('RAG callback attempted orchestration')
    monkeypatch.setattr(d, 'start', forbidden)
    monkeypatch.setattr(d, 'launch', forbidden)
    result = SimpleNamespace(candidates=[SimpleNamespace(file_name='reference.pdf', chunk_index=0, text='self-imaging')],
        stats=SimpleNamespace(hybrid_hits=1, returned=1, reranked=True, timings_ms={'hybrid': 1}))
    monkeypatch.setattr(app, 'get_runtime', lambda: (SimpleNamespace(search=lambda *a, **kw: result), None))
    import rag.generation.answer
    monkeypatch.setattr(rag.generation.answer, 'generate_answer', lambda *a: 'MMI uses self-imaging [1].')
    async def run():
        emitter = await context(d, RAG)
        await app.on_message(cl.Message(content='How does MMI work?'))
        wire = json.dumps(emitter.rows)
        assert 'MMI uses self-imaging' in wire and 'reference.pdf' in wire
        assert d.controller is None and pc.submits == 0
    asyncio.run(run())


def test_actual_callback_rejects_message_during_active_operation(tmp_path):
    c, pc = helpers.setup(tmp_path)
    d = DesignSession(c.settings, root=tmp_path)
    async def run():
        emitter = await context(d)
        async with app.lock():
            await app.on_message(cl.Message(content='Another design'))
        wire = json.dumps(emitter.rows, ensure_ascii=False)
        assert 'Không tạo run/job mới' in wire
        assert d.controller is None and pc.submits == 0
    asyncio.run(run())


def test_manual_profile_renders_all_json_and_png_without_agents(tmp_path, monkeypatch):
    from rag.ui.manual_simulation import MANUAL, defaults
    from rag.orchestration.factory import resume_run as real_resume
    from rag.orchestration.tools.simulation import SimulationTool
    from rag.orchestration.agents import SpecialistAgents
    c, pc = helpers.setup(tmp_path)
    d = DesignSession(c.settings, root=tmp_path / 'manual_runs')
    def resume(*a, **kw):
        controller = real_resume(*a, **kw)
        controller.simulation = SimulationTool(c.settings, lambda: pc)
        return controller
    monkeypatch.setattr('rag.ui.design_session.resume_run', resume)
    def forbidden(*a, **kw): pytest.fail('Manual UI called agents')
    monkeypatch.setattr(SpecialistAgents, '__init__', forbidden)
    old_get = pc.get_job
    def get(job_id):
        job = old_get(job_id)
        job['result']['extra_server_field'] = {'custom_value': 12345}
        job['artifacts'].append({'filename': 'result.png'})
        return job
    pc.get_job = get
    async def run():
        emitter = await context(d, MANUAL)
        cl.user_session.set('design_options', defaults())
        element = cl.CustomElement(name='ManualSimulationForm', props={'form_id': 'test-form', 'submitted': False})
        cl.user_session.set('manual_form', element)
        a = cl.Action(name='run_manual', label='Run', payload={'form_id': 'test-form', 'parameters': defaults()})
        await app.run_manual(a)
        wire = json.dumps(emitter.rows, ensure_ascii=False)
        assert 'spectra' in wire and 'T31' in wire
        assert 'documents' in wire and 'data:image/png;base64,' in wire
        assert 'JSON đầy đủ' not in wire and 'result.png' in wire
        assert 'succeeded' in wire and pc.submits == 1
        await app.run_manual(a)
        assert pc.submits == 1
    asyncio.run(run())


def test_manual_table_rejects_invalid_fields_and_chat_text(tmp_path, monkeypatch):
    from rag.ui.manual_simulation import MANUAL, defaults, form_rows
    c, pc = helpers.setup(tmp_path)
    d = DesignSession(c.settings, root=tmp_path)
    def forbidden(*a, **kw): pytest.fail('Invalid form or chat attempted submission')
    monkeypatch.setattr(d, 'start_manual', forbidden)
    async def run():
        emitter = await context(d, MANUAL)
        el = cl.CustomElement(name='ManualSimulationForm', props={
            'form_id': 'current', 'rows': form_rows(), 'submitted': False, 'error': ''})
        cl.user_session.set('manual_form', el)
        await cl.Message(content='Form', elements=[el]).send()
        await app.run_manual(cl.Action(name='run_manual', payload={
            'form_id': 'current', 'parameters': {**defaults(), 'mmi_width_um': ''}}))
        assert el.props['error'] and not el.props['submitted']
        await app.run_manual(cl.Action(name='run_manual', payload={
            'form_id': 'stale', 'parameters': defaults()}))
        await app.on_message(cl.Message(content='python scripts/run_solver.py meep-mmi-2x2'))
        wire = json.dumps(emitter.rows, ensure_ascii=False)
        assert 'ManualSimulationForm' in wire
        assert 'Bảng nhập không thuộc phiên' in wire
        assert 'Tin nhắn không được dùng' in wire
        assert pc.submits == 0
    asyncio.run(run())
