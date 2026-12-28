"""Readable local directories for downloaded remote simulation artifacts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any


_LOCAL_TIMEZONE = timezone(timedelta(hours=7), name="ICT")
_WORKFLOW_LABELS = {
    "meep_mode_waveguide": "mpb-mode",
    "meep_fdtd_waveguide": "meep-waveguide",
    "meep_mmi_coupler": "meep-mmi",
    "meep_mmi_2x2": "meep-mmi-2x2",
    "meep_sin_mmi_3d": "sin350-mmi-3d",
    "mode_waveguide": "lumerical-mode",
    "silicon_waveguide": "lumerical-waveguide",
}


def _job_time(created_at: Any) -> datetime:
    if isinstance(created_at, str):
        try:
            parsed = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(_LOCAL_TIMEZONE)
        except ValueError:
            pass
    return datetime.now(_LOCAL_TIMEZONE)


def local_artifact_dir(
    root: str | Path,
    job: dict[str, Any],
    workflow: str,
) -> Path:
    """Create a timestamped job folder; retain the full remote ID in job.json."""
    job_id = str(job["job_id"])
    safe_id = re.sub(r"[^a-zA-Z0-9]", "", job_id).lower()
    if not safe_id:
        raise ValueError("Remote job_id cannot be used as a local folder name")
    label = _WORKFLOW_LABELS.get(workflow) or re.sub(
        r"[^a-z0-9]+", "-", workflow.lower()
    ).strip("-")[:32] or "simulation"
    stamp = _job_time(job.get("created_at")).strftime("%Y%m%d-%H%M%S")
    root_path = Path(root).expanduser().resolve()
    root_path.mkdir(parents=True, exist_ok=True)

    for id_length in dict.fromkeys((8, 12, len(safe_id))):
        candidate = root_path / f"{stamp}_{label}_{safe_id[:id_length]}"
        if candidate.exists():
            marker = candidate / "job.json"
            if marker.is_file():
                try:
                    if json.loads(marker.read_text(encoding="utf-8")).get("job_id") == job_id:
                        return candidate
                except (OSError, ValueError, TypeError):
                    pass
            continue
        candidate.mkdir()
        (candidate / "job.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "workflow": workflow,
                    "created_at": job.get("created_at"),
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )
        return candidate

    raise FileExistsError(f"Cannot choose a unique local folder for remote job {job_id}")
