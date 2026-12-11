"""Xem lai lich su hoi dap (khong can tai model):

  python scripts/history.py list [--limit 20]
  python scripts/history.py show last          (hoac mot doan dau cua id)
  python scripts/history.py search "wafer"
  python scripts/history.py delete <id> --yes
"""
import argparse

from rag.config import load_settings
from rag.memory.history import HistoryStore


def fmt_time(value) -> str:
    return value.astimezone().strftime("%Y-%m-%d %H:%M")


def main() -> None:
    p = argparse.ArgumentParser(description="Lich su hoi dap RAG")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list", help="Cac phien gan day")
    p_list.add_argument("--limit", type=int, default=20)
    p_show = sub.add_parser("show", help="Xem mot phien")
    p_show.add_argument("ref", help="'last' hoac doan dau cua id")
    p_search = sub.add_parser("search", help="Tim trong cau hoi va cau tra loi")
    p_search.add_argument("text")
    p_search.add_argument("--limit", type=int, default=10)
    p_delete = sub.add_parser("delete", help="Xoa mot phien")
    p_delete.add_argument("ref")
    p_delete.add_argument("--yes", action="store_true", help="Xac nhan xoa")
    args = p.parse_args()

    store = HistoryStore(load_settings().database_url)

    if args.cmd == "list":
        sessions = store.list_sessions(args.limit)
        if not sessions:
            print("Chua co lich su.")
        for s in sessions:
            print(f"{str(s['id'])[:8]}  {fmt_time(s['updated_at'])}  {s['turns']:>3} luot  {s['title']}")
        return

    if args.cmd == "search":
        hits = store.search(args.text, args.limit)
        if not hits:
            print("Khong thay.")
        for h in hits:
            answer = " ".join(h["answer"].split())[:140]
            print(f"[{str(h['session_id'])[:8]} #{h['turn_index']}] {fmt_time(h['created_at'])}")
            print(f"  Hoi : {h['question']}")
            print(f"  Dap : {answer}...")
        return

    session_id = store.resolve_session(args.ref)
    if session_id is None:
        raise SystemExit(f"Khong tim thay phien '{args.ref}' (hoac id bi mo ho). Dung 'list' de xem.")

    if args.cmd == "show":
        for t in store.get_turns(session_id):
            print(f"\n#{t['turn_index']}  {fmt_time(t['created_at'])}")
            print(f"Hoi: {t['question']}")
            print(f"Dap: {t['answer']}")
            cited = [s for s in t["sources"] if s.get("cited")]
            for s in cited:
                print(f"  [{s['ref']}] {s['file_name']} (chunk {s['chunk_index']})")
            if t["steps"]:
                print(f"  ({len(t['steps'])} buoc cong cu: {', '.join(s['name'] for s in t['steps'])})")
        return

    if args.cmd == "delete":
        if not args.yes:
            raise SystemExit("Them --yes de xac nhan xoa.")
        print("Da xoa." if store.delete_session(session_id) else "Khong xoa duoc.")


if __name__ == "__main__":
    main()
