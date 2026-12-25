"""Vá nhỏ cho code cũ để lớp LangChain dùng được đầy đủ. Mặc định chỉ in kế hoạch.

    python scripts/apply_lc_patches.py                 # xem trước (dry-run)
    python scripts/apply_lc_patches.py --apply         # áp dụng
    python scripts/apply_lc_patches.py --apply --include-final-top-k

Mỗi vá thay một đoạn văn bản chính xác; không khớp thì báo lỗi và không sửa gì file đó.
Chạy lại nhiều lần an toàn (đoạn đã vá được nhận ra). Hãy commit git trước khi áp dụng.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATCHES = [
    ("candidate-tags", "src/rag/models.py",
     '    file_name: str = ""\n    rerank_score: float | None = None\n',
     '    file_name: str = ""\n    rerank_score: float | None = None\n    tags: list[str] = field(default_factory=list)\n',
     "Candidate mang tags của tài liệu (để biết chunk nào chỉ là abstract)."),
    ("filters-match-all", "src/rag/models.py",
     '    created_before: datetime | None = None\n\n    def is_empty(self) -> bool:\n',
     '    created_before: datetime | None = None\n'
     '    tags_match_all: bool = False  # True: phải có TẤT CẢ tag (@>); False: có BẤT KỲ tag (&&)\n\n'
     '    def is_empty(self) -> bool:\n',
     "SearchFilters.tags_match_all, mặc định False nên không đổi hành vi cũ."),
    ("sql-tag-operator", "src/rag/storage/relational.py",
     '        if f.tags:\n            clauses.append("tags && %s::text[]")\n            params.append(f.tags)\n',
     '        if f.tags:\n            op = "@>" if f.tags_match_all else "&&"\n            clauses.append(f"tags {op} %s::text[]")\n            params.append(f.tags)\n',
     "Lọc tag AND khi tags_match_all=True."),
    ("sql-select-tags", "src/rag/storage/relational.py",
     "SELECT c.id, c.doc_id, c.chunk_index, c.text, d.file_name\n",
     "SELECT c.id, c.doc_id, c.chunk_index, c.text, d.file_name, d.tags\n",
     "get_chunks trả thêm tags."),
    ("funnel-tags", "src/rag/retrieval/funnel.py",
     '            hit.file_name = row["file_name"]\n',
     '            hit.file_name = row["file_name"]\n            hit.tags = list(row.get("tags") or [])\n',
     "Funnel gắn tags vào Candidate."),
    ("toolbox-match-all", "src/rag/agent/tools.py",
     '            file_types=_str_list(args.get("file_types")),\n        )\n',
     '            file_types=_str_list(args.get("file_types")),\n            tags_match_all=True,\n        )\n',
     "Tool tìm kiếm của agent lọc tag theo AND."),
    ("toolbox-abstract-note", "src/rag/agent/tools.py",
     '            lines.append(\n                f"\\n[{ref}] {cand.file_name} (chunk {cand.chunk_index})\\n"\n',
     '            note = " [CHỈ ABSTRACT]" if "content_scope:abstract_only" in (getattr(cand, "tags", None) or []) else ""\n'
     '            lines.append(\n                f"\\n[{ref}] {cand.file_name} (chunk {cand.chunk_index}){note}\\n"\n',
     "Đánh dấu đoạn chỉ có abstract trong kết quả tool."),
    ("pyproject-lc-extra", "pyproject.toml",
     'ui = ["chainlit>=2.0,<3"]\n',
     'ui = ["chainlit>=2.0,<3"]\nlc = [\n  "langchain>=1.0",\n  "langgraph>=1.0",\n  "langchain-openai>=1.0",\n  "langgraph-checkpoint-postgres",\n]\n',
     "Extra [lc]: pip install -e '.[lc]'."),
]
OPTIONAL = [
    ("final-top-k-default", "src/rag/config.py",
     'final_top_k=int(_str("FINAL_TOP_K", "50")),',
     'final_top_k=int(_str("FINAL_TOP_K", "5")),',
     "Mặc định FINAL_TOP_K là 50 trong code nhưng 5 trong .env.example và README."),
]


def run(patches, apply: bool) -> int:
    failures = 0
    for pid, rel, old, new, why in patches:
        path = ROOT / rel
        if not path.is_file():
            print(f"[LỖI]  {pid}: không thấy {rel}")
            failures += 1
            continue
        text = path.read_text(encoding="utf-8")
        if new in text:
            print(f"[BỎ QUA] {pid}: đã áp dụng ({rel})")
        elif text.count(old) != 1:
            print(f"[LỖI]  {pid}: đoạn gốc khớp {text.count(old)} lần trong {rel}; file đã khác bản mong đợi, hãy vá tay")
            failures += 1
        elif apply:
            path.write_text(text.replace(old, new), encoding="utf-8")
            print(f"[ĐÃ VÁ] {pid}: {rel} - {why}")
        else:
            print(f"[SẼ VÁ] {pid}: {rel} - {why}")
    return failures


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--include-final-top-k", action="store_true")
    a = ap.parse_args()
    patches = PATCHES + (OPTIONAL if a.include_final_top_k else [])
    failures = run(patches, a.apply)
    if not a.apply:
        print("\nDry-run: chưa sửa gì. Thêm --apply để áp dụng.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
