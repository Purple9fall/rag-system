"""User-facing entrypoint routing; no model, retrieval, or FDTD requests."""
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys

import pytest

from rag.orchestration import cli, supervisor_cli

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT.parent / 'lumerical-automation/configs/sin350_baseline.json'


def test_no_arguments_only_writes_plan(monkeypatch, tmp_path):
    from rag.orchestration import llm
    # ROOT determines both output and the default sibling profile path.
    root = tmp_path / 'rag-system'
    profile = root.parent / 'lumerical-automation/configs/sin350_baseline.json'
    profile.parent.mkdir(parents=True)
    profile.write_text(PROFILE.read_text())
    monkeypatch.setattr(cli, 'ROOT', root)
    monkeypatch.setattr(llm, 'build_supervised_models', lambda *a: pytest.fail('Plan called models'))
    monkeypatch.setattr(cli, 'SupervisorSession', lambda *a, **kw: pytest.fail('Plan started campaign'))

    assert cli.main([]) == 0
    plans = list(root.glob('data/processed/design_runs/supervisor_plan_*/plan.json'))
    assert len(plans) == 1
    plan = json.loads(plans[0].read_text())
    assert plan['mode'] == 'supervisor'
    assert plan['llm_calls'] == plan['solver_calls'] == 0


@pytest.mark.parametrize('source', ['request', 'request-file', 'use-profile-targets'])
def test_request_defaults_to_supervisor_run(monkeypatch, tmp_path, source):
    import rag.config as rag_config
    from rag.orchestration import config, llm

    @dataclass
    class Settings:
        eda_job_wait_timeout: float = 10

    models = object()
    captured = {}
    monkeypatch.setattr(config, 'load_lc_settings', lambda: object())
    monkeypatch.setattr(llm, 'build_supervised_models', lambda _: models)
    monkeypatch.setattr(rag_config, 'load_settings', Settings)
    monkeypatch.setattr(cli, 'SiNMMI3DSimulator', lambda settings: settings)

    class Session:
        def __init__(self, contract, **kwargs):
            captured.update(kwargs)

        def run(self):
            captured['ran'] = True
            return {'status': 'finished_unverified', 'solver_calls': 0, 'token_usage': {}}

    monkeypatch.setattr(cli, 'SupervisorSession', Session)
    output = tmp_path / 'campaign'
    args = ['--profile', str(PROFILE), '--output', str(output), '--no-retrieval',
            '--solver-budget', '1', '--human-in-the-loop']
    if source == 'request':
        args += ['--request', 'Thiết kế MMI 2x2 tại 1550 nm']
    elif source == 'request-file':
        request_file = tmp_path / 'request.txt'
        request_file.write_text('Thiết kế MMI 2x2 tại 1550 nm')
        args += ['--request-file', str(request_file)]
    else:
        args += ['--use-profile-targets']

    assert cli.main(args) == 0
    assert captured['ran']
    assert captured['models'] is models
    assert captured['budget'].solver_calls == 1
    assert captured['human_checkpoint'] is not None
    assert captured['retriever_factory'] is None
    assert captured['use_profile_targets'] == (source == 'use-profile-targets')
    assert bool(captured['request']) == (source != 'use-profile-targets')


def test_compatibility_flags_use_same_plan(monkeypatch, tmp_path):
    output = tmp_path / 'plan'
    assert cli.main(['--mode', 'plan', '--profile', str(PROFILE), '--output', str(output),
                     '--controller', 'supervisor', '--backend', 'meep-sin3d', '--max-iter', '2']) == 0
    plan = json.loads((output / 'plan.json').read_text())
    assert plan['budgets']['solver_calls'] == 2
    assert plan['mode'] == 'supervisor'
    assert supervisor_cli.main is cli.main


def test_empty_request_rejected_before_building_models(monkeypatch, tmp_path):
    from rag.orchestration import llm
    monkeypatch.setattr(llm, 'build_supervised_models', lambda *a: pytest.fail('Empty CTKT called models'))
    output = tmp_path / 'invalid'
    with pytest.raises(SystemExit) as error:
        cli.main(['--request', '   ', '--profile', str(PROFILE), '--output', str(output)])
    assert error.value.code == 2
    assert not output.exists()


@pytest.mark.parametrize('script', ['lc_design.py', 'supervised_design.py', 'design.py'])
def test_script_aliases_expose_only_unified_help(script):
    result = subprocess.run([sys.executable, str(ROOT / 'scripts' / script), '--help'],
                            cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert 'usage: lc_design.py' in result.stdout
    assert '--solver-budget' in result.stdout
    assert '--controller' not in result.stdout
    assert '--backend' not in result.stdout
    assert '--optimizer' not in result.stdout
