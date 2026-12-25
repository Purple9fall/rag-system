"""Agent hoi dap co tri nho: python scripts/agent_chat.py [--resume last|<id>] [--no-save]

Moi cau hoi va tra loi duoc luu vao PostgreSQL.
Lenh: /history (cac phien gan day)  /recall <tu khoa> (tim trong cau hoi cu)
      /reset (bat dau phien moi)    /exit (thoat)
"""
import argparse
import json
import os

from openai import OpenAI

from rag.agent.agent import AgentAnswer, RagAgent, ToolStep
from rag.agent.catalog import DocumentCatalog
from rag.config import load_settings
from rag.factory import build_funnel
from rag.memory.history import HistoryStore
from rag.memory.toolbox import RestorableToolBox

HINT = "Neu bao thieu bang, chay lai: python scripts/init_db.py"


def make_client() -> OpenAI:
    base = os.getenv("LLM_API_BASE", "").strip() or None
    key = os.getenv("LLM_API_KEY", "").strip() or os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise SystemExit("Thiếu LLM_API_KEY trong file .env")
    return OpenAI(base_url=base, api_key=key, max_retries=5, timeout=120)


def print_step(step: ToolStep) -> None:
    args = json.dumps(step.args, ensure_ascii=False)
    first_line = step.result.splitlines()[0] if step.result else ""
    print(f"  -> {step.name}({args}) [{step.seconds:.1f}s] {first_line}")


def fmt_time(value) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M")


def resume_session(history: HistoryStore, agent: RagAgent, toolbox: RestorableToolBox, ref: str):
    session_id = history.resolve_session(ref)
    if session_id is None:
        return None
    turns = history.get_turns(session_id)
    agent.reset()
    for turn in turns:
        toolbox.restore_sources(turn["sources"])
    recent = turns[-agent.max_history_turns :]
    agent.history = [
        message
        for t in recent
        for message in (
            {"role": "user", "content": t["question"]},
            {"role": "assistant", "content": t["answer"]},
        )
    ]
    return session_id, turns


def save_turn(
    history: HistoryStore,
    session_id: str | None,
    question: str,
    answer: AgentAnswer,
    new_sources: list[dict],
) -> str | None:
    cited = {c["ref"] for c in answer.cited}
    sources = [{**s, "cited": s["ref"] in cited} for s in new_sources]
    steps = [
        {
            "name": s.name,
            "args": s.args,
            "seconds": round(s.seconds, 2),
            "summary": s.result.splitlines()[0] if s.result else "",
        }
        for s in answer.steps
    ]
    try:
        if session_id is None:
            session_id = history.create_session()
        history.add_turn(session_id, question, answer.text, sources, steps)
    except Exception as exc:  # noqa: BLE001
        print(f"(Khong luu duoc lich su: {exc}. {HINT})")
    return session_id


def new_sources_since(toolbox: RestorableToolBox, before: set[str]) -> list[dict]:
    refs = sorted((r for r in toolbox.sources if r not in before), key=lambda r: int(r[1:]))
    return [{"ref": r, **toolbox.sources[r]} for r in refs]


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent hoi dap co tri nho")
    parser.add_argument(
        "--resume",
        nargs="?",
        const="last",
        default=None,
        help="Tiep tuc phien cu: 'last' hoac mot doan dau cua id (xem /history)",
    )
    parser.add_argument("--no-save", action="store_true", help="Khong luu lich su")
    args = parser.parse_args()

    settings = load_settings()
    history = HistoryStore(settings.database_url)
    print("Dang tai model (chi mot lan)...")
    funnel = build_funnel(settings)
    toolbox = RestorableToolBox(funnel, DocumentCatalog(settings.database_url))
    agent = RagAgent(make_client(), settings.llm_model, toolbox, on_step=print_step)

    session_id: str | None = None
    if args.resume:
        try:
            resumed = resume_session(history, agent, toolbox, args.resume)
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(f"Loi doc lich su: {exc}\n{HINT}")
        if resumed is None:
            raise SystemExit(f"Khong tim thay phien '{args.resume}' (hoac id bi mo ho). Dung /history de xem.")
        session_id, turns = resumed
        print(f"Tiep tuc phien {session_id[:8]} ({len(turns)} luot). Cac cau hoi gan nhat:")
        for t in turns[-3:]:
            print(f"  #{t['turn_index']} {t['question']}")

    print("San sang. /history, /recall <tu khoa>, /reset, /exit.")

    while True:
        try:
            question = input("\nBan > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            continue
        if question in {"/exit", "/quit"}:
            break
        if question == "/reset":
            agent.reset()
            session_id = None
            print("Da bat dau phien moi.")
            continue
        if question == "/history":
            try:
                for s in history.list_sessions(10):
                    print(f"  {str(s['id'])[:8]}  {fmt_time(s['updated_at'])}  {s['turns']} luot  {s['title']}")
            except Exception as exc:  # noqa: BLE001
                print(f"Loi doc lich su: {exc}. {HINT}")
            continue
        if question.startswith("/recall"):
            keyword = question[len("/recall"):].strip()
            if not keyword:
                print("Dung: /recall <tu khoa>")
                continue
            try:
                hits = history.search(keyword, limit=5)
            except Exception as exc:  # noqa: BLE001
                print(f"Loi doc lich su: {exc}. {HINT}")
                continue
            if not hits:
                print("Khong thay trong lich su.")
            for h in hits:
                print(f"  [{str(h['session_id'])[:8]} #{h['turn_index']}] {fmt_time(h['created_at'])}  {h['question']}")
            continue

        before = set(toolbox.sources)
        try:
            answer = agent.ask(question)
        except Exception as exc:  # noqa: BLE001
            print(f"Loi: {exc}")
            print("Goi python scripts/check_llm.py de kiem tra ket noi LLM.")
            continue

        print(f"\nAgent > {answer.text}")
        if answer.hit_step_limit:
            print("(Agent da het luot tim kiem va tra loi tu bang chung thu duoc.)")
        if answer.cited:
            print("\nNguon:")
            for s in answer.cited:
                print(f"  [{s['ref']}] {s['file_name']} (chunk {s['chunk_index']})")

        if not args.no_save:
            session_id = save_turn(
                history, session_id, question, answer, new_sources_since(toolbox, before)
            )


if __name__ == "__main__":
    main()
