"""Áp các ô đã tick trong ref_review.md vào questions_50.jsonl.

    python pic_bench/apply_refs.py pic_bench/questions_50.jsonl pic_bench/ref_review.md

Quy ước: chỉ tick `- [x]` cho file mà bạn đã MỞ ra và thấy các gold_facts nằm trong đó.
Câu nào có ít nhất một ô tick sẽ được ghi ref_docs và đặt gold_status = "verified".
Câu không tick gì được giữ nguyên (không bị chạy trong benchmark cho tới khi đủ dữ liệu).
"""
import argparse
import json
import re
from pathlib import Path

HEAD = re.compile(r"^##\s+(Q\d+)\b")
TICK = re.compile(r"^- \[[xX]\]\s+`([^`]+)`")


def parse(md: str) -> dict[str, list[str]]:
    refs, cur = {}, None
    for line in md.splitlines():
        m = HEAD.match(line)
        if m:
            cur = m.group(1)
            continue
        t = TICK.match(line)
        if t and cur:
            refs.setdefault(cur, [])
            if t.group(1) not in refs[cur]:
                refs[cur].append(t.group(1))
    return refs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", type=Path)
    ap.add_argument("review", type=Path)
    ap.add_argument("--out", type=Path, help="Mặc định ghi đè dataset (có tạo .bak)")
    a = ap.parse_args()
    refs = parse(a.review.read_text(encoding="utf-8"))
    rows = [json.loads(l) for l in a.dataset.read_text(encoding="utf-8").splitlines() if l.strip()]
    changed = 0
    for r in rows:
        if r["id"] in refs:
            r["ref_docs"] = refs[r["id"]]
            r["gold_status"] = "verified"
            changed += 1
    unknown = set(refs) - {r["id"] for r in rows}
    if unknown:
        print("Bỏ qua id không có trong dataset:", sorted(unknown))
    out = a.out or a.dataset
    if out == a.dataset:
        a.dataset.with_suffix(a.dataset.suffix + ".bak").write_text(a.dataset.read_text(encoding="utf-8"), encoding="utf-8")
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    print(f"Đã cập nhật ref_docs cho {changed} câu -> {out}")


if __name__ == "__main__":
    main()
