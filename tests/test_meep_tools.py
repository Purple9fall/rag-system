"""Remote Meep contract checks without starting a solver or using the network."""

from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from rag.integrations import meep_tools


class FakeEDAClient:
    def __init__(self, *, ready: bool = True, job_status: str = "succeeded"):
        self.ready = ready
        self.job_status = job_status
        self.submitted: list[tuple[str, dict, dict]] = []
        self.downloaded: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def health(self):
        return {"meep_ready": self.ready, "meep": {"available": self.ready}}

    def run_workflow(self, workflow, params, **kwargs):
        self.submitted.append((workflow, params, kwargs))
        return {
            "job_id": "job-123",
            "created_at": "2026-12-11T02:35:27.561092+00:00",
            "status": self.job_status,
            "artifacts": [
                {"filename": "spectrum.json"},
                {"filename": "spectrum.png"},
            ],
        }

    def download_artifact(self, job_id, filename, dest):
        assert job_id == "job-123"
        self.downloaded.append(filename)
        return Path(dest) / filename


@pytest.mark.parametrize(
    ("run", "expected_workflow", "expected_param"),
    [
        (meep_tools.run_meep_mode_waveguide, "meep_mode_waveguide", "num_modes"),
        (meep_tools.run_meep_fdtd_waveguide, "meep_fdtd_waveguide", "num_wavelengths"),
        (meep_tools.run_meep_mmi_coupler, "meep_mmi_coupler", "output_offset_um"),
        (meep_tools.run_meep_mmi_2x2, "meep_mmi_2x2", "input_offset_um"),
    ],
)
def test_meep_workflow_payload_and_artifacts(monkeypatch, tmp_path, run, expected_workflow, expected_param):
    fake = FakeEDAClient()
    monkeypatch.setattr(meep_tools, "build_eda_client", lambda _settings: fake)
    settings = SimpleNamespace(
        eda_download_dir=str(tmp_path),
        eda_job_poll_interval=2.0,
        eda_job_wait_timeout=1800.0,
    )

    job = run(settings=settings)

    workflow, params, options = fake.submitted[0]
    assert workflow == expected_workflow
    assert expected_param in params
    assert params["save_plot"] is True
    assert options["timeout"] == 1800.0
    assert fake.downloaded == ["spectrum.json", "spectrum.png"]
    labels = {
        "meep_mode_waveguide": "mpb-mode",
        "meep_fdtd_waveguide": "meep-waveguide",
        "meep_mmi_coupler": "meep-mmi",
        "meep_mmi_2x2": "meep-mmi-2x2",
    }
    folder = tmp_path / f"20261211-093527_{labels[expected_workflow]}_job123"
    assert job["local_artifacts"] == [
        str(folder / "spectrum.json"),
        str(folder / "spectrum.png"),
    ]
    assert job["local_artifact_dir"] == str(folder)
    assert '"job_id": "job-123"' in (folder / "job.json").read_text(encoding="utf-8")


def test_meep_unavailable_does_not_submit(monkeypatch):
    fake = FakeEDAClient(ready=False)
    monkeypatch.setattr(meep_tools, "build_eda_client", lambda _settings: fake)

    job = meep_tools.run_meep_mode_waveguide(settings=SimpleNamespace())

    assert job["status"] == "unavailable"
    assert fake.submitted == []


def test_meep_mmi_2x2_sends_complete_contract_and_skips_download_on_failure(monkeypatch, tmp_path):
    fake = FakeEDAClient(job_status="failed")
    monkeypatch.setattr(meep_tools, "build_eda_client", lambda _settings: fake)
    settings = SimpleNamespace(
        eda_download_dir=str(tmp_path),
        eda_job_poll_interval=2.0,
        eda_job_wait_timeout=1800.0,
    )

    job = meep_tools.run_meep_mmi_2x2(
        mmi_length_um=24.0,
        mmi_width_um=4.2,
        wg_width_nm=600.0,
        input_offset_um=0.8,
        output_offset_um=0.9,
        port_length_um=4.0,
        wavelength_min_um=1.52,
        wavelength_max_um=1.58,
        num_wavelengths=9,
        core_index=2.8,
        cladding_index=1.45,
        resolution=25,
        pml_um=1.2,
        compute_transmission_matrix=False,
        settings=settings,
    )

    workflow, params, _ = fake.submitted[0]
    assert workflow == "meep_mmi_2x2"
    assert params == {
        "mmi_length_um": 24.0,
        "mmi_width_um": 4.2,
        "wg_width_nm": 600.0,
        "input_offset_um": 0.8,
        "output_offset_um": 0.9,
        "port_length_um": 4.0,
        "wavelength_min_um": 1.52,
        "wavelength_max_um": 1.58,
        "num_wavelengths": 9,
        "core_index": 2.8,
        "cladding_index": 1.45,
        "resolution": 25,
        "pml_um": 1.2,
        "compute_transmission_matrix": False,
        "dft_time": 400.,
        "technology": None,
        "save_plot": True,
    }
    assert job["status"] == "failed"
    assert fake.downloaded == []
    assert list(tmp_path.iterdir()) == []


def test_meep_mmi_2x2_cli_flags_and_failure_exit(monkeypatch, capsys):
    import scripts.run_solver as solver_cli

    captured = {}

    def fake_run(**kwargs):
        captured.update(kwargs)
        return {"status": "failed", "error": "solver error"}

    monkeypatch.setattr(solver_cli, "load_settings", lambda: SimpleNamespace())
    monkeypatch.setattr(solver_cli, "run_meep_mmi_2x2", fake_run)
    monkeypatch.setattr(sys, "argv", [
        "run_solver.py", "meep-mmi-2x2", "--length-um", "24", "--input-offset-um", "0.8",
        "--output-offset-um", "0.9", "--pml-um", "1.2", "--no-s-matrix", "--no-download",
    ])

    with pytest.raises(SystemExit) as exc:
        solver_cli.main()

    assert exc.value.code == 1
    assert captured["mmi_length_um"] == 24.0
    assert captured["input_offset_um"] == 0.8
    assert captured["output_offset_um"] == 0.9
    assert captured["pml_um"] == 1.2
    assert captured["compute_transmission_matrix"] is False
    assert captured["download_artifacts"] is False
    assert "solver error" in capsys.readouterr().out
