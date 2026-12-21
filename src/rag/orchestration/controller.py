"""Deterministic gates and checkpoints shared by all agent tools."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import os
from threading import Event

from .agents import BudgetExceeded
from .metrics import evaluate_mmi
from .reporting import write_report
from .schemas import Requirements, MMIParameters
from .validation import validate_candidate


class Controller:
    def __init__(self, settings, store, state, retrieval, simulation, *, plan_only=False):
        self.settings, self.store, self.state = settings, store, state
        self.retrieval, self.simulation = retrieval, simulation
        self.plan_only = plan_only
        self.agents = None
        self.stop_event = Event()
        self._workers = set()

    async def blocking(self, function, *args):
        """Drain an in-flight I/O worker before releasing the run's file lock."""
        worker = asyncio.create_task(asyncio.to_thread(function, *args))
        self._workers.add(worker)
        worker.add_done_callback(self._workers.discard)
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            self.stop_event.set()
            # A POST cannot safely be interrupted: persist its job ID or unknown outcome.
            while not worker.done():
                try:
                    await asyncio.shield(worker)
                except asyncio.CancelledError:
                    pass
                except Exception:
                    break
            if not worker.cancelled():
                worker.exception()  # Consume a worker error; the saved checkpoint remains authoritative.
            raise

    async def workflow(self, handler):
        """Cancel LlamaIndex's internal workflow too when the UI stops its caller."""
        try:
            return await handler
        except asyncio.CancelledError:
            await handler.cancel_run()
            raise

    def clean_error(self, exc):
        text = f"{type(exc).__name__}: {exc}"
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            text += " " + str(body.get("error", body))[:1200]
        for key, value in os.environ.items():
            if value and len(value) > 5 and any(s in key.upper() for s in ("KEY", "TOKEN", "PASSWORD")):
                text = text.replace(value, "[REDACTED]")
        return text[:2000]

    def save(self):
        self.store.save(self.state)

    def check_time(self):
        if self.stop_event.is_set():
            raise asyncio.CancelledError()
        if datetime.now(timezone.utc) >= datetime.fromisoformat(self.state.deadline):
            raise BudgetExceeded("Session deadline exceeded; extend on resume if needed")

    def repair(self, message):
        self.state.repairs += 1
        self.state.errors.append(self.clean_error(ValueError(message)))
        self.save()
        if self.state.repairs > self.state.limits.max_repairs:
            raise BudgetExceeded("Structured output/validation repair budget exhausted")

    def receipt(self):
        return {"status": self.state.status, "run_id": self.state.run_id,
                "has_requirements": self.state.requirements is not None,
                "has_knowledge": self.state.knowledge is not None,
                "has_valid_candidate": self.state.parameters is not None,
                "job_id": self.state.job_id, "job_status": (self.state.job or {}).get("status"),
                "has_evaluation": self.state.evaluation is not None,
                "questions": self.state.questions, "recent_errors": self.state.errors[-2:]}

    def require_active(self):
        self.check_time()
        if self.state.status in {"completed", "planned", "needs_input", "cancelled", "cancelling",
                                 "submission_unknown", "budget_exhausted", "failed"}:
            raise ValueError(f"Run cannot advance from {self.state.status}")

    def set_requirements(self, data: dict):
        self.require_active()
        if self.state.requirements is not None:
            raise ValueError("Requirements already recorded; do not overwrite")
        try:
            self.state.requirements = Requirements.model_validate(data)
        except ValueError as exc:
            self.repair(str(exc))
            raise
        self.save()
        self.store.event("requirements_recorded")
        return self.receipt()

    async def retrieve(self, query):
        self.require_active()
        if self.state.retrievals >= self.state.limits.max_retrievals:
            return {"error": "Retrieval budget exhausted", "evidence": [e.model_dump() for e in self.state.evidence]}
        self.state.retrievals += 1
        self.state.retrieval_queries.append(query)
        self.save()
        self.store.event("retrieval_started", query=query)
        try:
            rows = await self.blocking(self.retrieval.search, query)
        except Exception as exc:
            self.state.status = "failed"
            self.state.errors.append(self.clean_error(exc))
            self.save()
            raise
        existing = {e.evidence_id: e for e in self.state.evidence}
        for row in rows:
            existing[row.evidence_id] = row
        self.state.evidence = list(existing.values())
        self.save()
        self.store.event("retrieval_finished", count=len(rows))
        return [e.model_dump() for e in rows]

    async def knowledge_step(self):
        self.require_active()
        if self.state.requirements is None:
            raise ValueError("Record requirements before retrieval")
        if self.state.knowledge:
            return self.receipt()
        self.state.status = "retrieving"
        self.save()
        result = await self.agents.knowledge()
        if self.state.retrievals == 0:
            raise ValueError("Knowledge Agent must actually retrieve evidence")
        if self.state.status == "failed":
            raise RuntimeError("Retrieval service failed; cannot continue with fabricated evidence")
        self.state.knowledge = result
        self.state.status = "designing"
        self.save()
        self.store.event("knowledge_finished", evidence_ids=result.evidence_ids)
        return self.receipt()

    async def design_step(self):
        self.require_active()
        if not self.state.knowledge:
            raise ValueError("Knowledge Agent must finish before Design Agent")
        if self.state.parameters:
            return self.receipt()
        self.state.status = "designing"
        self.save()
        candidate = await self.agents.design()
        self.state.candidate = candidate
        self.state.status = "validating"
        self.save()
        self.store.event("candidate_recorded")
        missing = candidate.missing_fields + self.state.knowledge.missing_fields + self.state.knowledge.conflicts
        if missing:
            self.ask(missing)
            return self.receipt()
        try:
            self.state.parameters = validate_candidate(self.state, candidate)
        except ValueError as exc:
            self.repair(str(exc))
            self.store.event("validation_failed", error=self.clean_error(exc))
            self.state.status = "designing"
            self.save()
            return {**self.receipt(), "validation_error": str(exc)}
        self.state.status = "planned" if self.plan_only else "validated"
        self.save()
        self.store.event("candidate_validated", plan_only=self.plan_only)
        return self.receipt()

    async def simulate_step(self):
        self.require_active()
        if not self.state.parameters or (self.state.candidate is None and not self.state.manual_simulation):
            raise ValueError("No validated design; cannot call solver")
        if self.plan_only:
            raise ValueError("Plan-only run cannot submit")
        # Revalidate after resume before any side effect.
        validated = (MMIParameters.model_validate(self.state.parameters).model_dump()
                     if self.state.manual_simulation else validate_candidate(self.state, self.state.candidate))
        if validated != self.state.parameters:
            raise ValueError("Saved candidate and submitted parameters differ")
        self.store.event("simulation_started", job_id=self.state.job_id)
        try:
            self.simulation.stop_event = self.stop_event
            job = await self.blocking(self.simulation.execute, self.state, self.store)
        except Exception as exc:
            if self.state.job_id and self.state.status not in {"failed", "cancelled"}:
                self.state.status = "waiting"
            self.state.errors.append(self.clean_error(exc))
            self.save()
            raise
        self.state.status = "evaluating" if job.get("status") == "succeeded" else job.get("status", "failed")
        self.save()
        return self.receipt()

    async def evaluate_step(self):
        self.require_active()
        if not self.state.job or self.state.job.get("status") != "succeeded":
            raise ValueError("Evaluation requires a succeeded solver job")
        self.state.evaluation = evaluate_mmi(self.state.job.get("result") or {}, self.state.requirements)
        self.save()
        self.store.event("metrics_computed")
        self.state.explanation = ("Mô phỏng thủ công; thông số do người dùng nhập. Không gọi LLM."
                                  if self.state.manual_simulation else await self.agents.explain())
        self.state.status = "completed"
        self.save()
        self.store.event("evaluation_finished", verdict=self.state.evaluation["design_verdict"])
        return self.receipt()

    def ask(self, questions: list[str]):
        self.require_active()
        if not questions:
            raise ValueError("Specify concrete missing information")
        if self.state.job_id:
            raise ValueError("Cannot discard a submitted job to ask for a new design")
        self.state.questions = questions
        self.state.status = "needs_input"
        self.save()
        self.store.event("needs_input", questions=questions)
        return self.receipt()

    async def run(self, agents=None, llm=None):
        from .agents import SpecialistAgents
        from .supervisor import run_supervisor
        # CLI may explicitly override a previously persisted plan-only mode.
        self.state.plan_only = self.plan_only
        try:
            if self.state.status == "completed":
                if self.state.artifact_errors:
                    # Explicit resume may repair file transfers without regenerating the design/report explanation.
                    self.simulation.stop_event = self.stop_event
                    await self.blocking(self.simulation.execute, self.state, self.store)
                return self.state
            if self.state.status in {"cancelled", "needs_input", "submission_unknown"}:
                return self.state
            if self.state.status == "cancelling":
                await self.blocking(self.simulation.refresh_cancellation, self.state, self.store)
                if self.state.status != "evaluating":
                    return self.state
            self.check_time()
            if self.state.status == "failed" and not self.state.job_id:
                self.state.status = "validated" if self.state.parameters else "received"
                self.save()
            if self.state.status == "planned":
                if self.plan_only:
                    return self.state
                self.state.status = "validated"
            if self.state.job_id or (self.state.parameters and not self.plan_only):
                # Resume submitted jobs without letting a new LLM re-propose or re-submit.
                self.state.status = "waiting" if self.state.job_id else "validated"
                self.save()
                await self.simulate_step()
                if self.state.status == "evaluating":
                    if not self.state.manual_simulation:
                        self.agents = agents or SpecialistAgents(self, llm=llm)
                    await self.evaluate_step()
            else:
                if self.state.manual_simulation:
                    raise ValueError("Manual simulation requires a complete validated payload")
                self.agents = agents or SpecialistAgents(self, llm=llm)
                await run_supervisor(self, llm=llm)
            if self.state.status not in {"completed", "planned", "needs_input", "submission_unknown", "failed", "cancelled", "waiting"}:
                raise RuntimeError("Supervisor stopped without completing the required steps")
        except asyncio.CancelledError:
            self.stop_event.set()
            if self.state.job_id and self.state.status not in {"completed", "cancelled", "failed", "cancelling"}:
                self.state.status = "waiting"
            self.save()
            self.store.event("coordination_stopped", job_id=self.state.job_id)
        except BudgetExceeded as exc:
            self.state.status = "waiting" if self.state.job_id else "budget_exhausted"
            self.state.errors.append(self.clean_error(exc))
        except Exception as exc:
            if self.state.status not in {"submission_unknown", "waiting", "needs_input", "cancelled", "cancelling", "completed"}:
                self.state.status = "failed"
            error = self.clean_error(exc)
            if not self.state.errors or self.state.errors[-1] != error:
                self.state.errors.append(error)
        finally:
            # Workflow cancellation may stop its tool task before synchronous I/O ends.
            # Hold the file lock until every state-mutating worker has actually drained.
            while self._workers:
                try:
                    await asyncio.shield(asyncio.gather(*self._workers, return_exceptions=True))
                except asyncio.CancelledError:
                    self.stop_event.set()
            self.save()
            write_report(self.store, self.state)
        return self.state

