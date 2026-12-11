"""Remote Meep contract checks without starting a solver or using the network."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from rag.integrations import meep_tools


class FakeEDAClient:
    def __init__(self, *, ready: bool = True):
        self.ready = ready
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
            "status": "succeeded",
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
