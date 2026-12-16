"""Run a persistent Gemini multi-agent MMI design session (from the repo root)."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from rag.config import load_settings
from rag.orchestration.factory import create_run, resume_run
from rag.orchestration.reporting import write_report
from rag.orchestration.schemas import Limits


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", nargs="?", help="Natural-language design requirements")
    parser.add_argument("--request-file", type=Path)
    parser.add_argument("--platform", type=Path, help="Explicit platform YAML; never selected silently")
    parser.add_argument("--requirements", type=Path, help="Exact Requirements JSON instead of LLM extraction")
    parser.add_argument("--simulation-profile", default="configs/design/simulation_profiles/mmi_2x2_2d.yaml")
    parser.add_argument("--output-dir", default="data/processed/design_runs")
    parser.add_argument("--plan-only", action="store_true", help="Retrieve, design and validate without submitting")
    parser.add_argument("--resume", type=Path, help="Existing run folder")
    parser.add_argument("--answer", help="Additional information for a needs_input run")
    parser.add_argument("--attach-job", help="Attach matching PC job after an uncertain submit")
    parser.add_argument("--extend-minutes", type=int, default=0)
    parser.add_argument("--cancel", action="store_true")
    parser.add_argument("--probe", action="store_true", help="Only test Gemini function calling; no RAG/solver")
    parser.add_argument("--diagnose", action="store_true", help="Print local module/version/timeout info; no API call or keys")
    parser.add_argument("--max-llm-calls", type=int, default=None)
    parser.add_argument("--session-minutes", type=int, default=45)
    args = parser.parse_args()
    settings = load_settings()
    if args.diagnose:
        from rag.orchestration.agents import diagnose_llm
        print(json.dumps(diagnose_llm(settings), indent=2, ensure_ascii=False))
        return 0
    if args.probe:
        from rag.orchestration.agents import probe_llm, diagnose_llm
        details = diagnose_llm(settings)
        print(f"[probe] {details['revision']} | model={details['model']} | "
              f"module={details['agents_module']}", flush=True)
        print(json.dumps(await probe_llm(settings, on_progress=lambda m: print(m, flush=True)), ensure_ascii=False))
        return 0
    if args.resume:
        if args.request or args.request_file or args.platform or args.requirements:
            parser.error("Resume uses saved request/profiles; use --answer for missing information")
        c = resume_run(settings, args.resume, plan_only=args.plan_only)
    else:
        if args.answer or args.cancel or args.attach_job or args.extend_minutes:
            parser.error("--answer/--cancel/--attach-job/--extend-minutes require --resume")
        request = args.request_file.read_text(encoding="utf-8") if args.request_file else args.request
        if not request:
            parser.error("Provide a request or --request-file")
        c = create_run(settings, request, root=args.output_dir, platform_path=args.platform,
                       simulation_path=args.simulation_profile, plan_only=args.plan_only,
                       requirements=json.loads(args.requirements.read_text()) if args.requirements else None,
                       limits=Limits(max_llm_calls=args.max_llm_calls if args.max_llm_calls is not None else 30,
                                     session_seconds=args.session_minutes * 60))
    print(f"Run: {c.store.folder}", flush=True)
    with c.store.lock():
        # Reload after acquiring the lock, so another process cannot race the checkpoint.
        c.state = c.store.load()
        if args.resume and args.max_llm_calls is not None:
            c.state.limits = Limits(**{**c.state.limits.model_dump(), "max_llm_calls": args.max_llm_calls})
            if c.state.limits.max_llm_calls < c.state.llm_calls:
                parser.error("LLM call limit must be at least the already consumed count")
            if c.state.status == "budget_exhausted" and c.state.llm_calls < c.state.limits.max_llm_calls:
                c.state.status = "received"
        if args.extend_minutes < 0:
            parser.error("--extend-minutes must be nonnegative")
        if args.extend_minutes:
            c.state.deadline = (max(datetime.now(timezone.utc), datetime.fromisoformat(c.state.deadline))
                                + timedelta(minutes=args.extend_minutes)).isoformat()
            if c.state.status == "budget_exhausted" and c.state.llm_calls < c.state.limits.max_llm_calls:
                c.state.status = "received"
        if args.answer:
            if c.state.status != "needs_input" or c.state.job_id:
                parser.error("--answer only applies to a needs_input run without a job")
            c.state.request += "\nThông tin bổ sung của người dùng: " + args.answer
            c.state.requirements = None
            c.state.knowledge = None
            c.state.candidate = None
            c.state.parameters = None
            c.state.questions = []
            c.state.status = "received"
        c.save()
        if args.attach_job:
            c.simulation.attach(c.state, c.store, args.attach_job)
        if args.cancel:
            c.simulation.cancel(c.state, c.store)
            write_report(c.store, c.state)
        else:
            await c.run()
        print(json.dumps(c.receipt(), indent=2, ensure_ascii=False))
        print(f"Report: {c.store.folder / 'report.md'}")
    return 0 if c.state.status in {"completed", "planned", "needs_input", "cancelled"} else 1


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except Exception as exc:
        import os
        message = f"{type(exc).__name__}: {exc}"
        for key, value in os.environ.items():
            if value and len(value) > 5 and any(x in key.upper() for x in ("KEY", "TOKEN", "PASSWORD")):
                message = message.replace(value, "[REDACTED]")
        raise SystemExit(message[:2000]) from None
