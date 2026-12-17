"""Remote execution with persisted intent; never retry an uncertain POST."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from threading import Event

from rag.integrations.artifact_paths import local_artifact_dir
from rag.integrations.lumerical_tools import build_eda_client


class SimulationTool:
    def __init__(self, settings, client_factory=None):
        self.settings = settings
        self.client_factory = client_factory or (lambda: build_eda_client(settings))
        self.stop_event = Event()

    def check_stop(self):
        if self.stop_event.is_set():
            raise InterruptedError("Coordination stopped; PC job is not cancelled. Resume this run.")

    def execute(self, state, store):
        self.check_stop()
        s = self.settings
        server = (s.eda_server_url or "").rstrip("/")
        if not server:
            raise RuntimeError("EDA_SERVER_URL is not configured")
        if state.server and state.server != server:
            raise RuntimeError("EDA server differs from the server saved in this run")
        with self.client_factory() as client:
            if not state.job_id:
                if state.status in {"submitting", "submission_unknown"}:
                    state.status = "submission_unknown"
                    store.save(state)
                    raise RuntimeError("Submit outcome unknown. Inspect PC jobs and use --attach-job; no automatic resubmit.")
                if state.jobs_submitted >= state.limits.max_jobs:
                    raise RuntimeError("Simulation job budget exhausted")
                health = client.health()
                if not health.get("meep_ready"):
                    raise RuntimeError("Remote Meep is not ready")
                if not any(w.get("name") == "meep_mmi_2x2" for w in client.list_workflows()):
                    raise RuntimeError("Remote server has no meep_mmi_2x2 workflow")
                remaining = (datetime.fromisoformat(state.deadline) - datetime.now(timezone.utc)).total_seconds()
                if remaining < s.eda_job_wait_timeout:
                    raise RuntimeError("Insufficient session time for configured EDA wait; extend deadline explicitly")
                state.server = server
                state.fingerprint = hashlib.sha256(json.dumps(
                    {"server": server, "workflow": "meep_mmi_2x2", "params": state.parameters,
                     "profile": state.profile, "simulation_profile": state.simulation_profile},
                    sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                state.status = "submitting"
                self.check_stop()
                state.jobs_submitted += 1
                store.save(state)
                store.event("submit_intent", fingerprint=state.fingerprint)
                try:
                    job = client.submit_job("meep_mmi_2x2", params=state.parameters,
                                            timeout_seconds=int(s.eda_job_wait_timeout))
                    state.job_id = job["job_id"]
                except Exception as exc:
                    # Explicit client errors mean the request was rejected, not queued.
                    rejected = str(exc).startswith(tuple(f"HTTP {n}" for n in (400, 401, 403, 404, 422)))
                    state.status = "failed" if rejected else "submission_unknown"
                    store.save(state)
                    raise
                state.job = job
                state.status = "waiting"
                store.save(state)
                store.event("job_attached", job_id=state.job_id)
            until = min(time.monotonic() + s.eda_job_wait_timeout,
                        time.monotonic() + max(0, (datetime.fromisoformat(state.deadline)
                                                   - datetime.now(timezone.utc)).total_seconds()))
            while True:
                self.check_stop()
                job = client.get_job(state.job_id)
                state.job = job
                store.save(state)
                store.event("job_updated", job_id=state.job_id, status=job.get("status"),
                            duration_seconds=job.get("duration_seconds"))
                if job.get("status") in {"succeeded", "failed", "cancelled"}:
                    break
                if time.monotonic() >= until:
                    state.status = "waiting"
                    store.save(state)
                    raise TimeoutError("Polling stopped; PC job may still be running. Resume the same run.")
                self.stop_event.wait(max(0.01, s.eda_job_poll_interval))
            if job["status"] != "succeeded":
                state.status = job["status"]
                store.save(state)
                return job
            dest = local_artifact_dir(s.eda_download_dir, job, "meep_mmi_2x2")
            state.artifact_dir = str(dest)
            state.artifact_errors = []
            for artifact in job.get("artifacts") or []:
                self.check_stop()
                filename = artifact.get("filename", "")
                if not filename or Path(filename).name != filename or filename in {".", ".."}:
                    continue
                try:
                    saved = str(client.download_artifact(state.job_id, filename, dest))
                    if saved not in state.local_artifacts:
                        state.local_artifacts.append(saved)
                except Exception:
                    state.artifact_errors.append(f"Could not download {filename}; retry by resuming")
            store.save(state)
            return job

    def attach(self, state, store, job_id):
        if state.job_id and state.job_id != job_id:
            raise ValueError("Run already has a different job ID")
        if state.parameters is None or state.status not in {"submitting", "submission_unknown", "waiting"}:
            raise ValueError("Attach is only allowed for a submitted/uncertain run")
        if state.server != (self.settings.eda_server_url or "").rstrip("/"):
            raise ValueError("Server does not match saved submission")
        with self.client_factory() as client:
            job = client.get_job(job_id)
        if job.get("workflow") != "meep_mmi_2x2" or any(
                job.get("params", {}).get(k) != v for k, v in state.parameters.items()):
            raise ValueError("Remote job does not match saved workflow/parameters")
        state.job_id, state.job, state.status = job_id, job, "waiting"
        store.save(state)
        store.event("manual_attach", job_id=job_id)

    def cancel(self, state, store):
        if state.job_id:
            if state.server != (self.settings.eda_server_url or "").rstrip("/"):
                raise ValueError("Cannot cancel on a different server")
            with self.client_factory() as client:
                state.job = client.cancel_job(state.job_id)
            status = state.job.get("status")
            state.status = status if status in {"cancelled", "failed"} else (
                "evaluating" if status == "succeeded" else "cancelling")
        elif state.status in {"submitting", "submission_unknown"}:
            raise ValueError("Attach the unknown remote job before cancelling it")
        else:
            state.status = "cancelled"
        store.save(state)
        store.event("cancel_requested", job_id=state.job_id, status=state.status)

    def refresh_cancellation(self, state, store):
        """Observe the original job after a cancel request; do not restart it."""
        if not state.job_id or state.server != (self.settings.eda_server_url or "").rstrip("/"):
            raise ValueError("Cancellation checkpoint has no matching remote job/server")
        with self.client_factory() as client:
            state.job = client.get_job(state.job_id)
        remote_status = state.job.get("status")
        state.status = remote_status if remote_status in {"cancelled", "failed"} else (
            "evaluating" if remote_status == "succeeded" else "cancelling")
        store.save(state)
        return state.job

