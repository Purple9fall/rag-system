"""Atomic checkpoints, a process lock and an action log (no model reasoning)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from uuid import uuid4

from .schemas import Limits, RunState


class RunStore:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder).expanduser().resolve()
        self.on_event = None
        self._snapshot = None

    @classmethod
    def create(cls, root, request, *, profile=None, simulation_profile=None, limits=None):
        limits = limits or Limits()
        clock = datetime.now(timezone.utc)
        run_id = uuid4().hex
        stamp = clock.astimezone(timezone(timedelta(hours=7))).strftime("%Y%m%d-%H%M%S")
        store = cls(Path(root) / f"{stamp}_mmi-2x2_{run_id[:8]}")
        store.folder.mkdir(parents=True)
        state = RunState(run_id=run_id, request=request, limits=limits,
                         deadline=(clock + timedelta(seconds=limits.session_seconds)).isoformat(),
                         profile=profile or {}, simulation_profile=simulation_profile or {})
        store.save(state)
        store.event("created", run_id=run_id)
        return store, state

    def save(self, state: RunState):
        tmp = self.folder / "state.json.tmp"
        with tmp.open("w", encoding="utf-8") as handle:
            handle.write(state.model_dump_json(indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(self.folder / "state.json")
        self._snapshot = state.model_dump(mode="json")

    def load(self) -> RunState:
        return RunState.model_validate_json((self.folder / "state.json").read_text())

    def event(self, action: str, **details):
        event = {"time": datetime.now(timezone.utc).isoformat(), "action": action, **details}
        with (self.folder / "events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        if self.on_event:
            # The consumer queues immutable checkpoint data, never Chainlit calls here.
            self.on_event({**event, "state": self._snapshot})

    @contextmanager
    def lock(self):
        import fcntl
        with (self.folder / ".lock").open("a+") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Run is already open in another process") from exc
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

