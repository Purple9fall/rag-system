"""Chainlit-independent lifecycle: one worker/run, durable locks, queued facts."""
from __future__ import annotations

import asyncio
from concurrent.futures import Future
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from queue import Queue
from threading import Thread, Lock

from rag.orchestration.factory import create_run, resume_run
from rag.orchestration.persistence import RunStore
from rag.orchestration.reporting import write_report
from rag.orchestration.schemas import Limits, Requirements
from rag.orchestration.validation import load_profile

RAG = "Hỏi đáp RAG"
PLAN = "MMI — chỉ đề xuất"
FULL = "MMI — chạy đầy đủ"
MODES = (RAG, PLAN, FULL)
NO_PROFILE = "Không chọn — cần thông tin từ yêu cầu/tài liệu"
NO_RUN = "Chưa chọn phiên"


def redact(text, settings=None):
    """Also sanitize exports and API exceptions; never serialize Settings into the UI."""
    text = str(text)
    secrets = [v for k, v in os.environ.items()
               if any(word in k.upper() for word in ("KEY", "TOKEN", "PASSWORD", "DATABASE_URL"))]
    if settings:
        secrets += [v for k, v in vars(settings).items()
                    if any(word in k.lower() for word in ("key", "token", "password", "database_url"))
                    and isinstance(v, str)]
    for value in sorted(set(secrets), key=len, reverse=True):
        if value and len(value) > 5:
            text = text.replace(value, "[REDACTED]")
    return text


@asynccontextmanager
async def safe_step(step, settings):
    """Chainlit renders exceptions from __aexit__; sanitize BEFORE that boundary."""
    async with step:
        try:
            yield step
        except Exception as exc:
            raise RuntimeError(redact(f"{type(exc).__name__}: {exc}", settings)) from None


def profiles(directory="configs/design/platforms"):
    root = Path(directory).resolve()
    options = {NO_PROFILE: None}
    for path in sorted(root.glob("*.yaml")):
        if path.is_symlink() or path.resolve().parent != root:
            continue
        row = load_profile(path)
        label = f"{path.stem} · {row.get('platform', '?')} · {row.get('validation_status', 'unverified')}"
        options[label] = path
    return options


def local_runs(root):
    """Only direct, non-symlink checkpoint folders; IDs come from this inventory."""
    root = Path(root).resolve()
    rows = {}
    for path in sorted(root.glob("*/state.json"), reverse=True):
        if path.is_symlink() or path.parent.is_symlink() or path.resolve().parent.parent != root:
            continue
        try:
            state = RunStore(path.parent).load()
        except (ValueError, OSError):
            continue
        rows[path.parent.name] = (path.parent, state)
    return rows


def selected_run(root, name):
    if name not in local_runs(root):
        raise ValueError("Chỉ chọn phiên từ danh sách checkpoint local.")
    return local_runs(root)[name][0]


class Execution:
    """Dedicated asyncio loop in a thread; UI consumes Queue only on its own loop."""
    def __init__(self, controller, *, operation="run", answer=None, extend=False, llm=None):
        self.controller = controller
        self.events = Queue()
        self.done = Future()
        self.loop = self.task = None
        self._stop = False
        self._guard = Lock()
        self.operation, self.answer, self.extend, self.llm = operation, answer, extend, llm
        self.thread = Thread(target=self._worker, daemon=True, name="mmi-design-run")
        self.thread.start()

    def stop(self):
        with self._guard:
            if self._stop:
                return
            self._stop = True
            self.controller.stop_event.set()
            if self.loop and self.task and not self.task.done():
                self.loop.call_soon_threadsafe(self.task.cancel)

    def _worker(self):
        try:
            state = asyncio.run(self._work())
            self.done.set_result(state)
        except BaseException as exc:
            self.done.set_exception(exc)
        finally:
            self.controller.store.on_event = None

    async def _work(self):
        c = self.controller
        with c.store.lock():
            c.state = c.store.load()  # Fresh under the cross-process lock.
            c.store.on_event = self.events.put
            if self._stop:
                c.store.event("coordination_stopped", job_id=c.state.job_id)
                write_report(c.store, c.state)
                return c.state
            if self.extend:
                c.state.deadline = (max(datetime.now(timezone.utc), datetime.fromisoformat(c.state.deadline))
                                    + timedelta(minutes=45)).isoformat()
                if c.state.status == "budget_exhausted" and c.state.llm_calls < c.state.limits.max_llm_calls:
                    c.state.status = "received"
                c.save()
                c.store.event("deadline_extended", minutes=45)
            if self.operation == "submit":
                if c.state.status != "planned" or not c.state.parameters or c.state.job_id or c.state.jobs_submitted:
                    raise ValueError("Ứng viên đã chạy hoặc không còn ở trạng thái planned.")
                c.plan_only = c.state.plan_only = False
                c.save()
            if self.answer:
                if c.state.status != "needs_input" or c.state.job_id:
                    raise ValueError("Chỉ bổ sung cho needs_input chưa gửi job.")
                c.state.request += "\nThông tin bổ sung của người dùng: " + self.answer
                c.state.requirements = c.state.knowledge = c.state.candidate = c.state.parameters = None
                c.state.questions = []
                c.state.status = "received"
                c.save()
                c.store.event("user_information_added")
            # Probe/cancel do not construct retrieval or LLM clients.
            with self._guard:
                self.loop = asyncio.get_running_loop()
                self.task = asyncio.current_task()
                if self._stop:
                    c.store.event("coordination_stopped", job_id=c.state.job_id)
                    write_report(c.store, c.state)
                    return c.state
            if self.operation == "cancel":
                if c.state.status == "completed" or (c.state.job or {}).get("status") in {"succeeded", "failed", "cancelled"}:
                    raise ValueError("Job đã kết thúc; không gửi lại yêu cầu hủy.")
                try:
                    await c.blocking(c.simulation.cancel, c.state, c.store)
                    # API acknowledgement is not proof of cancellation. Observe same job.
                    while c.state.status == "cancelling" and not c.stop_event.is_set():
                        await c.blocking(c.simulation.refresh_cancellation, c.state, c.store)
                        c.store.event("job_updated", job_id=c.state.job_id,
                                      status=(c.state.job or {}).get("status"))
                        if c.state.status == "cancelling":
                            await asyncio.sleep(max(.05, c.settings.eda_job_poll_interval))
                        c.check_time()
                except asyncio.CancelledError:
                    c.store.event("coordination_stopped", job_id=c.state.job_id)
                finally:
                    c.save()
                    write_report(c.store, c.state)
                return c.state
            return await c.run(llm=self.llm)


class DesignSession:
    def __init__(self, settings, *, root=None):
        self.settings = settings
        self.root = Path(root or os.getenv("DESIGN_RUNS_DIR", "data/processed/design_runs")).resolve()
        self.controller = None
        self.execution = None

    @property
    def busy(self):
        return self.execution is not None and not self.execution.done.done()

    def start(self, request, mode, platform_label=NO_PROFILE):
        if mode not in (PLAN, FULL):
            raise ValueError("Chế độ hỏi đáp không được gọi solver.")
        if self.busy or self.controller:
            raise ValueError("Phiên đã có run. Tiếp tục phiên hiện tại hoặc tạo chat mới.")
        options = profiles()
        if platform_label not in options:
            raise ValueError("Platform profile không có trong danh sách cấu hình.")
        self.controller = create_run(self.settings, request, root=self.root,
                                     platform_path=options[platform_label], plan_only=mode == PLAN,
                                     limits=Limits(max_jobs=1))
        return self.launch()

    def start_manual(self, values):
        from .manual_simulation import parse_form
        if self.busy or self.controller:
            raise ValueError('Chat đã có run. Resume hoặc tạo chat mới để chạy bộ tham số khác.')
        parameters = parse_form(values)
        self.controller = create_run(self.settings, 'Mô phỏng MMI 2×2 thủ công; tham số do người dùng nhập.',
                                     root=self.root, simulation_path=None)
        state = self.controller.state
        state.manual_simulation = True
        state.parameters = parameters
        state.requirements = Requirements(wavelength_min_um=parameters['wavelength_min_um'],
                                          wavelength_max_um=parameters['wavelength_max_um'])
        state.status = 'validated'
        self.controller.save()
        return self.launch()

    def launch(self, *, name=None, operation="run", answer=None, extend=False, llm=None):
        if self.busy:
            raise ValueError("Đang có tác vụ. Không gửi thêm job; dùng Stop để dừng chờ.")
        if name:
            folder = selected_run(self.root, name)
            if self.controller and self.controller.store.folder != folder:
                raise ValueError("Chat này đã gắn với run khác. Tạo chat mới để chọn phiên khác.")
            self.controller = resume_run(self.settings, folder)
        if not self.controller:
            raise ValueError("Chọn phiên local cần tiếp tục trong cài đặt chat.")
        # Fresh tool/stop token on every resume. Candidate/payload remain on disk.
        self.controller = resume_run(self.settings, self.controller.store.folder)
        self.execution = Execution(self.controller, operation=operation, answer=answer, extend=extend, llm=llm)
        return self.execution

    def stop(self):
        if self.busy:
            self.execution.stop()

    def snapshot(self):
        return self.controller.store.load() if self.controller else None

    def downloads(self):
        if not self.controller:
            raise ValueError("Chưa có run.")
        store = self.controller.store
        state = store.load()
        files = []
        for name in ("state.json", "report.md"):
            path = store.folder / name
            if path.is_file() and not path.is_symlink():
                files.append((name, redact(path.read_text(), self.settings).encode()))
        # Only artifacts from the saved run, under the configured download root.
        root = Path(self.settings.eda_download_dir).resolve()
        artifact_dir = Path(state.artifact_dir).resolve() if state.artifact_dir else None
        for value in state.local_artifacts:
            path = Path(value)
            if (not artifact_dir or path.is_symlink() or not path.is_file()
                    or not artifact_dir.is_relative_to(root) or path.resolve().parent != artifact_dir):
                continue
            if path.suffix.lower() == ".png":
                files.append((path.name, path.read_bytes()))
            elif path.suffix.lower() == ".json":
                files.append((path.name, redact(path.read_text(), self.settings).encode()))
        return files
