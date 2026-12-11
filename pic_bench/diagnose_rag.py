"""Kiểm tra kho RAG: có bao nhiêu tài liệu/chunk, tag nào đang có, và thử truy vấn không lọc.

    python pic_bench/diagnose_rag.py ["câu hỏi thử"]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Cho phép chạy mà không cần `pip install -e .`: thêm <gốc repo>/src vào đường dẫn import
_SRC = Path(__file__).resolve().parents[1] / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
from rag.config import load_settings  # noqa: E402
from rag.factory import build_stores  # noqa: E402


def step(title, fn):
    print(f"\n== {title}")
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        print(f"  LỖI: {type(exc).__name__}: {exc}")


def main():
    question = sys.argv[1] if len(sys.argv) > 1 else "optical waveguide mode"
    s = load_settings()
    print(f"DATABASE_URL = {s.database_url.split('@')[-1]}")
    print(f"QDRANT_URL   = {s.qdrant_url} | collection = {s.qdrant_collection}")
    pg, qd = build_stores(s)

    def pg_counts():
        with pg._connect() as c:
            print("  documents:", c.execute("SELECT count(*) AS n FROM documents").fetchone()["n"])
            print("  chunks   :", c.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"])
            print("  tài liệu không có tag:", c.execute("SELECT count(*) AS n FROM documents WHERE cardinality(tags)=0").fetchone()["n"])
    step("PostgreSQL", pg_counts)

    def tags():
        with pg._connect() as c:
            rows = c.execute("SELECT t, count(*) AS n FROM documents, unnest(tags) t GROUP BY t ORDER BY n DESC LIMIT 25").fetchall()
        for r in rows:
            print(f"  {r['n']:>4}  {r['t']}")
        if not rows:
            print("  (không có tag nào)")
    step("Tag đang dùng (top 25)", tags)

    def names():
        with pg._connect() as c:
            rows = c.execute("SELECT file_name FROM documents ORDER BY created_at DESC LIMIT 15").fetchall()
        for r in rows:
            print("  ", r["file_name"])
    step("15 file nạp gần nhất", names)

    def qdrant():
        info = qd.client.get_collection(qd.collection)
        print("  points:", qd.client.count(qd.collection, exact=True).count)
        print("  trạng thái:", info.status)
    step("Qdrant", qdrant)

    def query():
        import os
        os.environ["RAG_SCOPE"] = "all"
        from rag_tool import retrieve
        for mode in ("dense", "hybrid_rerank"):
            try:
                cands = retrieve(mode, question, None, 5)
            except Exception as exc:  # noqa: BLE001
                print(f"  {mode}: LỖI {type(exc).__name__}: {exc}")
                continue
            print(f"  {mode}: {len(cands)} chunk")
            for c in cands:
                print("    -", c.file_name)
    step(f"Truy vấn thử không lọc: {question!r}", query)


if __name__ == "__main__":
    main()
