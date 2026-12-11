"""Human-readable artifact naming preserves job identity and avoids collisions."""

import json

from rag.integrations.artifact_paths import local_artifact_dir


def test_local_artifact_dir_uses_vietnam_time_and_reuses_same_job(tmp_path):
    job = {"job_id": "9997d19113e34671", "created_at": "2026-12-11T02:35:27Z"}

    folder = local_artifact_dir(tmp_path, job, "meep_mode_waveguide")

    assert folder.name == "20261211-093527_mpb-mode_9997d191"
    assert json.loads((folder / "job.json").read_text(encoding="utf-8")) == {
        "job_id": job["job_id"],
        "workflow": "meep_mode_waveguide",
        "created_at": job["created_at"],
    }
    assert local_artifact_dir(tmp_path, job, "meep_mode_waveguide") == folder


def test_local_artifact_dir_extends_id_on_collision(tmp_path):
    first = {"job_id": "9997d19113e34671", "created_at": "2026-12-11T02:35:27Z"}
    second = {"job_id": "9997d19177aabbcc", "created_at": "2026-12-11T02:35:27Z"}

    first_dir = local_artifact_dir(tmp_path, first, "meep_mode_waveguide")
    second_dir = local_artifact_dir(tmp_path, second, "meep_mode_waveguide")

    assert first_dir != second_dir
    assert second_dir.name.endswith("9997d19177aa")
