"""Gợi ý tài liệu ứng viên cho ref_docs của các câu còn [TODO], để NGƯỜI đọc và xác nhận.

    python pic_bench/suggest_refs.py pic_bench/questions_50.jsonl --out pic_bench/ref_review.md

Lưu ý quan trọng: gợi ý lấy từ chính hệ thống RAG đang được đo, nên nếu chọn ref_docs
chỉ vì nó đứng đầu danh sách thì Recall@5 sẽ cao ảo. Chỉ ghi một file vào ref_docs sau khi
mở tài liệu và thấy các gold_facts thực sự nằm trong đó.
"""
import argparse
import json
import sys
from pathlib import Path

# Chạy được cả khi file nằm trong pic_bench/ lẫn scripts/
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pic_bench"))
from rag_tool import retrieve  # noqa: E402


def needs_refs(r: dict) -> bool:
    """Câu chưa có ref_docs hợp lệ: danh sách rỗng, chuỗi rỗng hoặc còn [TODO]."""
    refs = [x for x in r.get("ref_docs") or [] if x.strip() and "[TODO" not in x]
    return not refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--out", type=Path, default=Path("pic_bench/ref_review.md"))
    ap.add_argument("--k", type=int, default=10, help="Số chunk lấy từ mỗi cấu hình truy xuất")
    ap.add_argument("--topic", action="store_true", help="Giới hạn theo topic_id của câu hỏi (mặc định: cả collection)")
    ap.add_argument("--ids", nargs="*", help="Chỉ xử lý các id này")
    ap.add_argument("--all", action="store_true", help="Cả những câu đã có ref_docs (để kiểm tra lại)")
    a = ap.parse_args()

    rows = [json.loads(l) for l in a.dataset.read_text(encoding="utf-8").splitlines() if l.strip()]
    todo = [r for r in rows if (a.all or needs_refs(r)) and (not a.ids or r["id"] in a.ids)]
    if not todo:
        print("Không có câu nào cần gợi ý (tất cả đã có ref_docs). Dùng --all để chạy lại cho mọi câu.")
        return
    out = ["# Duyệt ref_docs\n",
           "Gợi ý từ chính hệ thống RAG: **chỉ tick sau khi mở tài liệu và xác nhận các gold_facts có trong đó.** "
           "Nếu không tài liệu nào chứa đáp án, ghi chú `out_of_corpus` thay vì chọn bừa.\n"]
    empty = 0
    for r in todo:
        topic = r.get("topic_id") if a.topic else None
        found = {}
        for mode in ("dense", "hybrid_rerank"):
            try:
                cands = retrieve(mode, r["question"], topic, a.k)
            except Exception as exc:  # noqa: BLE001
                out.append(f"<!-- {r['id']} {mode}: {exc!r} -->")
                continue
            for rank, c in enumerate(cands, 1):
                d = found.setdefault(c.file_name, {"ranks": {}, "snippet": c.text})
                d["ranks"].setdefault(mode, rank)
        out.append(f"## {r['id']} · {r['category']} · {r['difficulty']}\n")
        out.append(f"**Câu hỏi:** {r['question']}\n")
        out.append(f"**Đáp án nháp:** {r['gold_answer']}\n")
        out.append("**gold_facts cần tìm thấy:** " + "; ".join(r["gold_facts"]) + "\n")
        for name, d in sorted(found.items(), key=lambda x: min(x[1]["ranks"].values())):
            ranks = ", ".join(f"{m}#{n}" for m, n in d["ranks"].items())
            snippet = d["snippet"][:300].replace("\n", " ")
            out.append(f"- [ ] `{name}` ({ranks})\n  > {snippet}…")
        if not found:
            empty += 1
            out.append("- (không truy xuất được gì: có thể kho chưa có tài liệu cho chủ đề này)")
        out.append("")
    a.out.write_text("\n".join(out), encoding="utf-8")
    print(f"Đã ghi {len(todo)} câu vào {a.out}")
    if todo and empty == len(todo):
        print("CẢNH BÁO: không câu nào truy xuất được gì. Chạy `python pic_bench/diagnose_rag.py` để kiểm tra kho và bộ lọc.")


if __name__ == "__main__":
    main()
