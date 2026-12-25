"""Regression tests for the scaffold's integration with this repository."""
import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from rag.orchestration.design_graph import build_design_graph, run_design
from rag.orchestration.eda.metrics import metrics_from_mmi_spectra
from rag.orchestration.eda.simulators import SyntheticMMISimulator
from rag.orchestration.eda.optimizer import OptimizerConfig
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.retriever import NullRetriever
from rag.orchestration.toolbox import KnowledgeToolBox
from rag.models import Candidate
from rag.ui.design_session import DesignSession
from rag.ui.manual_simulation import defaults, parse_form


def test_real_toolbox_adapts_existing_funnel_and_metadata():
    candidate = Candidate('c1', 'd1', 2, 0.9, 'abstract text', 'paper.pdf', tags=['content_scope:abstract_only'])
    class Metadata:
        def list_documents(self, *, tag, file_type):
            return [{'file_name': 'paper.pdf', 'tags': [tag]}]
        def get_context(self, doc_id, chunk_index, window):
            assert (doc_id, chunk_index, window) == ('d1', 2, 1)
            return [{'id': 'c1', 'chunk_index': 2, 'text': 'context'}]
    class Funnel:
        metadata = Metadata()
        def search(self, query, *, filters, final_top_k):
            assert filters.tags_match_all and filters.tags == ['mmi', 'sin']
            return SimpleNamespace(candidates=[candidate])
    box = KnowledgeToolBox(Funnel())
    result = box.run('search_documents', {'query': 'MMI', 'tags': ['mmi', 'sin']})
    assert '[S1]' in result and 'CHỈ ABSTRACT' in result
    assert box.sources['S1']['doc_id'] == 'd1'
    assert 'paper.pdf' in box.run('list_documents', {'tag': 'mmi'})
    assert 'context' in box.run('read_context', {'ref': 'S1'})


def test_two_inputs_cannot_pass_if_second_input_fails():
    spec = DesignSpec()
    from rag.orchestration.eda.spec import evaluate_spec
    spectra = {'wavelengths_um': [1.5, 1.55, 1.6], 'T31': [0.49]*3, 'T41': [0.49]*3,
               'T42': [0.80]*3, 'T32': [0.10]*3}
    metrics = metrics_from_mmi_spectra(spectra, center_um=1.55)
    assert metrics['input_1']['imbalance_db'] == 0
    assert not evaluate_spec(metrics, spec)['passed']


def test_graph_stops_when_remote_submit_or_poll_is_uncertain():
    class Uncertain:
        name = 'meep'
        calls = 0
        def simulate(self, params):
            self.calls += 1
            return {'status': 'failed', 'error': 'timed out', 'metrics': None, 'meta': {'stop_retry': True}}
    simulator = Uncertain()
    graph = build_design_graph(retriever=NullRetriever(), simulator=simulator, max_iterations=8)
    state = run_design(graph, DesignSpec())
    assert state['status'] == 'simulator_error' and simulator.calls == 1


def test_design_session_approval_reuses_graph_and_writes_report(tmp_path):
    session = DesignSession(DesignSpec(), retriever=NullRetriever(), simulator=SyntheticMMISimulator(),
                            pause_before_simulation=True, root=tmp_path, optimizer=OptimizerConfig(method="random"))
    planned = session.advance()
    assert planned['status'] == 'awaiting_simulation' and not planned['history']
    folder = session.folder
    original = planned['candidate']
    after = session.advance()
    assert after['history'][0]['params'] == original
    assert session.folder == folder and (folder / 'report.md').exists()
    while session.pending_simulation():
        after = session.advance()
    assert after['status'] == 'passed'
    assert json.loads((folder / 'history.json').read_text())['status'] == 'passed'


def test_manual_form_contract_survives_replacement():
    assert parse_form(defaults())['mmi_length_um'] == 22
    with pytest.raises(ValueError):
        parse_form({**defaults(), 'input_offset_um': 0.11})


def test_chainlit_profiles_and_manual_callback(tmp_path, monkeypatch):
    pytest.importorskip('chainlit')
    spec = importlib.util.spec_from_file_location('migration_chainlit', Path('scripts/chainlit_app.py'))
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    storage = {'operation_lock': asyncio.Lock()}
    monkeypatch.setattr(app.cl, 'user_session', SimpleNamespace(get=storage.get, set=storage.__setitem__))
    class Element:
        props = {'submitted': False, 'form_id': 'form'}
        async def update(self):
            pass
    storage['manual_form'] = Element()
    calls = []
    def fake_run(**params):
        calls.append(params)
        return {'status': 'succeeded', 'result': {'metrics_center': {'excess_loss_db': .2}}, 'local_artifacts': []}
    monkeypatch.setattr('rag.integrations.meep_tools.run_meep_mmi_2x2', fake_run)
    async def no_artifacts(paths):
        pass
    monkeypatch.setattr(app, 'show_artifacts', no_artifacts)
    async def run():
        profiles = await app.chat_profiles()
        assert len(profiles) == 5
        action = SimpleNamespace(payload={'form_id': 'form', 'parameters': defaults()})
        await app.run_manual(action)
        await app.run_manual(action)
    asyncio.run(run())
    assert len(calls) == 1
    assert storage['manual_form'].props['status'] == 'succeeded'
    assert storage['manual_form'].props['documents'][0]['data']['metrics_center']['excess_loss_db'] == .2
