"""Browser-only deterministic fixture. No network, API keys, databases or real PC jobs.

PYTHONPATH=src:tests/orchestration chainlit run tests/ui/chainlit_fixture.py --host 127.0.0.1 --port 8031 --headless
"""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace

import chainlit as cl
from rag.ui import design_session
from rag.orchestration.tools.simulation import SimulationTool
from test_orchestrator import scripted_llm, FakeRetrieval, FakeClient, PARAMS, result

ROOT = Path(tempfile.mkdtemp(prefix='rag-chainlit-browser-'))
os.environ['DESIGN_RUNS_DIR'] = str(ROOT / 'runs')
settings = SimpleNamespace(llm_model='fixture-no-api', eda_server_url='http://fixture.test',
                           eda_job_wait_timeout=10, eda_job_poll_interval=.3,
                           eda_download_dir=str(ROOT / 'simulations'))
original_create, original_resume = design_session.create_run, design_session.resume_run
CLIENTS = {}


class BrowserPC(FakeClient):
    def submit_job(self, workflow, params, **kw):
        self.params = params
        (ROOT / 'submits.jsonl').open('a').write(json.dumps(params) + '\n')
        return super().submit_job(workflow, params, **kw)

    def get_job(self, job_id):
        job = super().get_job(job_id)
        job['params'] = self.params
        if self.polls < 10 and not self.cancelled:
            job['status'] = 'running'
            job['duration_seconds'] = round(self.polls * .3, 1)
        elif self.cancelled:
            job['status'] = 'cancelled'
        n = self.params['num_wavelengths']
        job['result'] = {'parameters': self.params, 'spectra': {
            'wavelengths_um': [1.54 + .02 * i / (n - 1) for i in range(n)],
            **{key: [.49] * n for key in ('T31', 'T41', 'T32', 'T42')}}}
        job['artifacts'].append({'filename': 'result.png'})
        return job

    def download_artifact(self, job_id, filename, dest):
        path = Path(dest) / filename
        if filename.endswith('.png'):
            # Explicit fixture image, not a simulated field.
            from PIL import Image, ImageDraw
            image = Image.new('RGB', (640, 180), 'white')
            ImageDraw.Draw(image).text((25, 70), 'BROWSER FIXTURE - NOT A MEEP RESULT', fill='black')
            image.save(path)
            return path
        path.write_text(json.dumps(self.get_job(job_id)['result']))
        return path


def wire(c):
    c.retrieval = FakeRetrieval()
    pc = CLIENTS.setdefault(c.state.run_id, BrowserPC())
    pc.params = c.state.parameters or PARAMS
    c.simulation = SimulationTool(settings, lambda: pc)
    original_run = c.run
    async def run(agents=None, llm=None):
        model = scripted_llm()
        if c.state.parameters:
            model._script = model._script[-1:]
        else:
            # Match the explicitly loaded simulation profile, preserving validation.
            proposal = model._script[5][1]['result']
            proposal['parameters'] = {**proposal['parameters'], **c.state.simulation_profile.get('parameters', {})}
            if c.plan_only:
                model._script = model._script[:6] + [('finish_run', {})]
        original_chat = model.achat
        async def delayed(*a, **kw):
            await asyncio.sleep(.25)
            return await original_chat(*a, **kw)
        # Bind the fixture's deterministic response delay without changing real AgentLLM.
        object.__setattr__(model, 'achat', delayed)
        return await original_run(agents=agents, llm=model)
    c.run = run
    return c


def create(*a, **kw): return wire(original_create(*a, **kw))
def resume(*a, **kw): return wire(original_resume(*a, **kw))
design_session.create_run, design_session.resume_run = create, resume

spec = importlib.util.spec_from_file_location('fixture_app', Path('scripts/chainlit_app.py'))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
app.load_settings = lambda: settings
start = app.on_chat_start


@cl.on_chat_start
async def fixture_start():
    await cl.Message(content='**BROWSER FIXTURE — tất cả dịch vụ và số liệu là dữ liệu test; không gọi Gemini/PC thật.**').send()
    await start()


class FixtureFunnel:
    def search(self, *a, **kw):
        return SimpleNamespace(candidates=[SimpleNamespace(file_name='fixture-reference.pdf', chunk_index=0,
            text='TEST: Multimode interference uses self-imaging.')],
            stats=SimpleNamespace(hybrid_hits=1, returned=1, reranked=True, timings_ms={'hybrid': 1}))


app.get_runtime = lambda: (FixtureFunnel(), None)
# generate_answer is imported lazily by the UI; patch only in this fixture process.
import rag.generation.answer
rag.generation.answer.generate_answer = lambda *a: 'FIXTURE: MMI sử dụng self-imaging [1].'
# Diagnostic buttons are also fixtures; they must never fall through to real API calls.
import rag.orchestration.agents
async def fixture_probe(*a, **kw):
    return {'fixture': True, 'tool_calls': 2, 'status': 'test-only'}
rag.orchestration.agents.probe_llm = fixture_probe
import rag.integrations.lumerical_tools
rag.integrations.lumerical_tools.build_eda_client = lambda *a, **kw: BrowserPC()
print(f'BROWSER_FIXTURE_ROOT={ROOT}', flush=True)
