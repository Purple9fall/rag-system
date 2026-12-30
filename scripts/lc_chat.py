"""Hỏi đáp với agent tri thức LangChain (có trí nhớ theo thread).

    python scripts/lc_chat.py
    python scripts/lc_chat.py --thread demo --verbose
    python scripts/lc_chat.py --postgres        # lưu trí nhớ vào PostgreSQL (cần langgraph-checkpoint-postgres)

Lệnh: /new (thread mới)  /exit
"""
import argparse
import uuid

from langgraph.checkpoint.memory import InMemorySaver

from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.knowledge_agent import ask, build_knowledge_agent
from rag.orchestration.llm import build_chat_model
from rag.orchestration.runtime import build_runtime, build_simulator
from rag.orchestration.tools import build_eda_tools, build_knowledge_tools


def loop(rt, llm, checkpointer, thread: str, verbose: bool, with_eda: bool) -> None:
    tools = build_knowledge_tools(rt.toolbox)
    if with_eda and rt.lc.eda_backend == "meep":
        print('Thiết kế Meep: dùng python scripts/lc_design.py --request "CTKT của bạn" --human-in-the-loop.')
        with_eda = False
    if with_eda:
        tools += build_eda_tools(build_simulator(rt.lc, rt.rag_settings), DesignSpec())
    agent = build_knowledge_agent(llm, tools, checkpointer=checkpointer)
    print(f"Sẵn sàng (thread={thread}, backend EDA={rt.lc.eda_backend if with_eda else 'tắt'}). /new, /exit.")
    while True:
        try:
            q = input("\nBạn > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            continue
        if q in {"/exit", "/quit"}:
            break
        if q == "/new":
            thread = uuid.uuid4().hex[:8]
            from rag.orchestration.toolbox import KnowledgeToolBox
            rt.toolbox = KnowledgeToolBox(rt.funnel)
            tools = build_knowledge_tools(rt.toolbox)
            if with_eda:
                tools += build_eda_tools(build_simulator(rt.lc, rt.rag_settings), DesignSpec())
            agent = build_knowledge_agent(llm, tools, checkpointer=checkpointer)
            print(f"Thread mới: {thread}")
            continue
        try:
            out = ask(agent, q, thread_id=thread, toolbox=rt.toolbox)
        except Exception as exc:  # noqa: BLE001
            print(f"Lỗi: {type(exc).__name__}: {exc}")
            continue
        if verbose:
            for c in out["tool_calls"]:
                print(f"  -> {c['name']}({c['args']})")
        print(f"\nAgent > {out['text']}")
        if out["cited"]:
            print("\nNguồn:")
            for s in out["cited"]:
                print(f"  [{s['ref']}] {s['file_name']} (chunk {s['chunk_index']})")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--thread", default="default")
    p.add_argument("--verbose", action="store_true", help="In các tool-call của mỗi lượt")
    p.add_argument("--postgres", action="store_true", help="Checkpointer PostgreSQL thay vì RAM")
    p.add_argument("--no-eda", action="store_true", help="Chỉ dùng tool tri thức")
    a = p.parse_args()

    print("Đang khởi tạo (funnel, model)...")
    rt = build_runtime()
    llm = build_chat_model(rt.lc)
    if a.postgres:
        from langgraph.checkpoint.postgres import PostgresSaver

        with PostgresSaver.from_conn_string(rt.rag_settings.database_url) as cp:
            cp.setup()
            loop(rt, llm, cp, a.thread, a.verbose, not a.no_eda)
    else:
        loop(rt, llm, InMemorySaver(), a.thread, a.verbose, not a.no_eda)


if __name__ == "__main__":
    main()
