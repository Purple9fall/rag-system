"""Manual runs use real checkpoint/execution logic with a fake PC, never an LLM."""
import asyncio

import pytest

from rag.orchestration.agents import SpecialistAgents
from rag.orchestration.schemas import Requirements
from rag.ui.manual_simulation import defaults, parse_form
from test_orchestrator import setup


def manual(tmp_path):
    c, pc = setup(tmp_path)
    c.state.manual_simulation = True
    c.state.parameters = parse_form(defaults())
    c.state.requirements = Requirements(wavelength_min_um=1.50, wavelength_max_um=1.60)
    c.state.status = 'validated'
    c.save()
    return c, pc


def test_manual_executes_and_resumes_without_llm_or_second_submit(tmp_path, monkeypatch):
    c, pc = manual(tmp_path)
    def forbidden(*args, **kwargs):
        pytest.fail('Manual mode constructed an LLM')
    monkeypatch.setattr(SpecialistAgents, '__init__', forbidden)
    state = asyncio.run(c.run())
    assert state.status == 'completed', state.errors
    assert pc.submits == 1 and state.llm_calls == state.retrievals == 0
    assert state.job['result']['spectra']['T31']
    assert state.local_artifacts
    assert state.evaluation['design_verdict'] == 'not_evaluated'
    asyncio.run(c.run())
    assert pc.submits == 1


def test_uncertain_manual_post_does_not_resubmit(tmp_path):
    c, pc = manual(tmp_path)
    pc.fail_submit = True
    asyncio.run(c.run())
    assert c.state.status == 'submission_unknown'
    asyncio.run(c.run())
    assert pc.submits == 1


@pytest.mark.parametrize('patch', [
    {'mmi_width_um': 1.2}, {'resolution': '20.5'}, {'core_index': 'nan'},
    {'wavelength_max_um': 1.4}, {'compute_transmission_matrix': 'false'},
])
def test_reject_bad_input(patch):
    with pytest.raises(ValueError):
        parse_form({**defaults(), **patch})


def test_invalid_payload_never_submits(tmp_path):
    c, pc = manual(tmp_path)
    c.state.parameters['core_index'] = 0.5
    asyncio.run(c.run())
    assert c.state.status == 'failed' and pc.submits == 0
