"""Collect four answers per question without opening Chainlit.

Run from the repository root with the same .env as Chainlit. Progress is saved
after every answer; rerunning the command skips successful answers.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
from pathlib import Path

from rag.config import load_settings
from rag.factory import build_funnel
from rag.generation.answer import build_llm, generate_answer, generate_llm_only_answer
from rag.generation.combined_answer import generate_combined_answer
from rag.generation.web_answer import generate_web_answer, search_web
from rag.models import SearchFilters


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS = ROOT / "pic_bench/questions_50_comparison.jsonl"
DEFAULT_OUTPUT = ROOT / "data/processed/answer_comparison"
MODES = ("rag", "llm_only", "web_only", "rag_web")


class RateLimitStop(Exception):
    """Stop a batch rather than repeat a rejected API call for every question."""


def is_rate_limited(exc: Exception) -> bool:
    return (
        getattr(exc, "status_code", None) == 429
        or type(exc).__name__ == "RateLimitError"
        or "Error code: 429" in str(exc)
    )


def load_questions(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)) or any(not str(row.get("question", "")).strip() for row in rows):
        raise ValueError("Mỗi câu hỏi cần id duy nhất và nội dung không rỗng")
    return rows


def error_text(exc: Exception) -> str:
    message = f"{type(exc).__name__}: {exc}"
    for name in ("DATABASE_URL", "QDRANT_API_KEY", "EMBEDDING_API_KEY", "RERANK_API_KEY",
                 "LLM_API_KEY", "OPENAI_API_KEY", "TAVILY_API_KEY"):
        secret = os.getenv(name, "")
        if len(secret) > 5:
            message = message.replace(secret, "[REDACTED]")
    return message[:500]


def save_json(path: Path, rows: list[dict]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def save_reports(output: Path, rows: list[dict]) -> None:
    columns = ["id", "category", "question", *MODES, "rag_sources", "web_sources", "errors"]
    with (output / "answers.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            modes = row.get("answers", {})
            writer.writerow({
                "id": row["id"],
                "category": row.get("category", ""),
                "question": row["question"],
                **{mode: modes.get(mode, {}).get("text", "") for mode in MODES},
                "rag_sources": "; ".join(
                    f"{s['file_name']} (chunk {s['chunk_index']})" for s in row.get("rag_sources", [])
                ),
                "web_sources": "; ".join(s["url"] for s in row.get("web_sources", [])),
                "errors": "; ".join(
                    f"{mode}: {entry['error']}" for mode, entry in modes.items() if entry.get("error")
                ),
            })

    lines = ["# So sánh bốn chế độ trả lời", "",
             "Chưa chấm độ chính xác. Đối chiếu từng câu trả lời và đoạn nguồn trước khi đánh giá.", ""]
    labels = {"rag": "RAG", "llm_only": "LLM only", "web_only": "Web only", "rag_web": "RAG + Web"}
    for row in rows:
        lines.extend((f"## {row['id']} — {row['question']}", ""))
        for mode in MODES:
            answer = row.get("answers", {}).get(mode, {})
            lines.extend((f"### {labels[mode]}", "",
                          answer.get("text") or answer.get("error") or "Chưa chạy.", ""))
        if row.get("rag_sources"):
            lines.append("**Nguồn RAG:** " + "; ".join(
                f"[R{i}] {s['file_name']} (chunk {s['chunk_index']})"
                for i, s in enumerate(row["rag_sources"], 1)
            ))
            lines.append("")
        if row.get("web_sources"):
            lines.append("**Nguồn web:** " + "; ".join(
                f"[W{i}] {s['title']} — {s['url']}"
                for i, s in enumerate(row["web_sources"], 1)
            ))
            lines.append("")
    (output / "answers.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, help="Chạy N câu đầu; dùng để chạy thử một phần")
    parser.add_argument("--delay", type=float, default=2.0, help="Số giây nghỉ giữa hai câu (mặc định: 2)")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit phải lớn hơn 0")
    if args.delay < 0:
        parser.error("--delay không được âm")

    questions = load_questions(args.questions)
    if not questions:
        parser.error("File câu hỏi đang rỗng")
    # load_settings() reads .env into the environment.
    settings = load_settings()
    if not os.getenv("TAVILY_API_KEY"):
        parser.error("Thiếu TAVILY_API_KEY trong .env")
    llm = build_llm(settings.llm_model)
    funnel = None

    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    state_path = output / "answers.json"
    previous = {}
    if state_path.exists():
        previous = {row["id"]: row for row in json.loads(state_path.read_text(encoding="utf-8"))}
    rows = []
    for question in questions:
        old = previous.get(question["id"], {})
        if old and old.get("question") != question["question"]:
            parser.error(f"{question['id']} đã đổi nội dung; dùng --output-dir khác để chạy bộ câu hỏi mới")
        rows.append({"id": question["id"], "category": question.get("category", ""),
                     "question": question["question"], "answers": old.get("answers", {}),
                     "rag_sources": old.get("rag_sources", []), "web_sources": old.get("web_sources", [])})

    def record(row: dict, mode: str, fn=None, *, error: str | None = None) -> None:
        if row["answers"].get(mode, {}).get("status") == "ok":
            return
        started = time.monotonic()
        if error is not None:
            result = {"status": "error", "error": error}
            rate_limited = False
        else:
            try:
                result = {"status": "ok", "text": fn()}
                rate_limited = False
            except Exception as exc:
                result = {"status": "error", "error": error_text(exc)}
                rate_limited = is_rate_limited(exc)
        result["latency_s"] = round(time.monotonic() - started, 2)
        row["answers"][mode] = result
        save_json(state_path, rows)
        label = "OK" if result["status"] == "ok" else result["error"]
        print(f"  {mode}: {label} ({result['latency_s']} s)", flush=True)
        if rate_limited:
            raise RateLimitStop(f"{mode} nhận HTTP 429 ở {row['id']}")

    stopped = False
    try:
        selected = rows[:args.limit] if args.limit else rows
        for position, row in enumerate(selected, 1):
            if all(row["answers"].get(mode, {}).get("status") == "ok" for mode in MODES):
                print(f"[{position}/{len(selected)}] {row['id']}: đã hoàn tất, bỏ qua", flush=True)
                continue
            print(f"[{position}/{len(selected)}] {row['id']}: {row['question']}", flush=True)
            rag_candidates = []
            web_sources = []
            rag_error = None
            web_error = None

            if any(row["answers"].get(mode, {}).get("status") != "ok" for mode in ("rag", "rag_web")):
                try:
                    if funnel is None:
                        funnel = build_funnel(settings)
                    rag_candidates = funnel.search(row["question"], filters=SearchFilters()).candidates
                    row["rag_sources"] = [
                        {"file_name": c.file_name, "chunk_index": c.chunk_index,
                         "doc_id": c.doc_id, "text": c.text} for c in rag_candidates
                    ]
                    save_json(state_path, rows)
                except Exception as exc:
                    rag_error = error_text(exc)
                    if is_rate_limited(exc):
                        raise RateLimitStop(f"Truy xuất RAG nhận HTTP 429 ở {row['id']}") from None

            if rag_error:
                record(row, "rag", error=rag_error)
            else:
                record(row, "rag", lambda: generate_answer(llm, row["question"], rag_candidates))

            record(row, "llm_only", lambda: generate_llm_only_answer(llm, row["question"]))

            if any(row["answers"].get(mode, {}).get("status") != "ok" for mode in ("web_only", "rag_web")):
                try:
                    web_sources = search_web(row["question"])
                    row["web_sources"] = [
                        {"title": s.title, "url": s.url, "content": s.content} for s in web_sources
                    ]
                    save_json(state_path, rows)
                except Exception as exc:
                    web_error = error_text(exc)
                    if is_rate_limited(exc):
                        raise RateLimitStop(f"Tìm kiếm web nhận HTTP 429 ở {row['id']}") from None

            if web_error:
                record(row, "web_only", error=web_error)
            else:
                record(row, "web_only", lambda: generate_web_answer(llm, row["question"], web_sources))

            if rag_error or web_error or not rag_candidates or not web_sources:
                causes = [x for x in (rag_error, web_error) if x]
                if not rag_candidates and not rag_error:
                    causes.append("Không có đoạn RAG")
                if not web_sources and not web_error:
                    causes.append("Không có nguồn web")
                record(row, "rag_web", error="; ".join(causes))
            else:
                record(row, "rag_web", lambda: generate_combined_answer(
                    llm, row["question"], rag_candidates, web_sources
                ))

            save_reports(output, rows)
            if position < len(selected) and args.delay:
                time.sleep(args.delay)
    except RateLimitStop as exc:
        stopped = True
        print(f"Dừng batch: {exc}. Kiểm tra quota/rate limit của dịch vụ rồi chạy lại cùng lệnh.", flush=True)
    finally:
        save_reports(output, rows)
    print(f"Đã lưu: {output / 'answers.md'} và {output / 'answers.csv'}", flush=True)
    if stopped:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
