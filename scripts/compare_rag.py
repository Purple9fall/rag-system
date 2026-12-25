"""So sánh LLM thuần với RAG không có hybrid + rerank (dense-only) trên cùng bộ câu hỏi.

    python scripts/compare_rag.py pic_bench/questions.jsonl
    python scripts/compare_rag.py pic_bench/questions.jsonl --systems llm_only rag_basic rag_hybrid_rerank

Mặc định chỉ chạy llm_only và rag_basic; thêm rag_hybrid_rerank qua --systems.
Đặt thư mục pic_bench/ ở gốc repo (cạnh scripts/) và chạy trong venv đã `pip install -e .`.
"""
import argparse
import csv
import json
import math
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pic_bench"))
from run_benchmark import K, citation_accuracy, error_cause, load, make_judge, recall_at_k  # noqa: E402

DEFAULT_OUT = Path("data/processed/01_photonicICfundamental/compare")


# ---------- thống kê cặp ----------
def mcnemar_exact(only_a: int, only_b: int) -> float:
    """p-value hai phía (kiểm định dấu chính xác) trên các câu mà hai hệ thống khác kết quả."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = min(only_a, only_b)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def bootstrap_ci(diffs: list[float], n: int, seed: int) -> tuple[float, float]:
    rng = random.Random(seed)
    m = len(diffs)
    means = sorted(sum(rng.choice(diffs) for _ in range(m)) / m for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def fmt(x, pct=True):
    if x is None:
        return "n/a"
    return f"{x * 100:.1f}%" if pct else f"{x:.2f}"


# ---------- chạy một hệ thống ----------
INVALID = {"system_error", "judge_error"}


def run_system(name, fn, questions, judge, sink, done, save, delay):
    for q in questions:
        key = (name, q["id"])
        if key in done:
            sink.append(done[key])
            print(f"  [{name}] {q['id']}: dùng lại kết quả cũ", flush=True)
            continue
        t = time.time()
        err = None
        try:
            out = fn(q["question"], q.get("topic_id"))
        except Exception as exc:  # noqa: BLE001
            out, err = {"answer": "", "retrieved": [], "cited": []}, f"system: {exc!r}"
        latency = time.time() - t
        verdict = None
        if not err:
            try:
                verdict = judge(q, out)
            except Exception as exc:  # noqa: BLE001
                err = f"judge: {type(exc).__name__}: {str(exc)[:200]}"
        correct = bool(verdict and verdict.correct)
        ret = recall_at_k(out["retrieved"], q["ref_docs"], K)
        cit = citation_accuracy(out["cited"], out["retrieved"], q["ref_docs"])
        if err:
            cause = "system_error" if err.startswith("system") else "judge_error"
        else:
            cause = error_cause(None, ret, correct, cit)
            if cause == "generation_error" and not out["retrieved"]:
                cause = "wrong_without_retrieval"
        sink.append({
            "system": name, "id": q["id"], "category": q.get("category", ""),
            "correct": correct, "valid": cause not in INVALID,
            "fact_coverage": min(1.0, verdict.facts_covered / max(1, len(q["gold_facts"]))) if verdict else 0.0,
            "recall@5": ret, "citation_acc": cit, "cause": cause,
            "latency_s": round(latency, 2), "error": err,
            "answer": out["answer"], "judge_reason": verdict.reason if verdict else "",
        })
        save()
        label = "lỗi, chưa tính" if cause in INVALID else ("đúng" if correct else "sai")
        print(f"  [{name}] {q['id']}: {label} ({cause})", flush=True)
        if delay:
            time.sleep(delay)


# ---------- báo cáo ----------
def build_report(rows, systems, baseline, n_boot, seed):
    by = {s: {r["id"]: r for r in rows if r["system"] == s} for s in systems}
    valid = {s: {i for i, r in by[s].items() if r.get("valid", True)} for s in systems}
    ids = sorted(by[baseline])
    L = [f"# So sánh hệ thống ({len(ids)} câu hỏi, top-k={K})\n"]
    L.append("## Tổng hợp\n")
    L.append("| Hệ thống | Câu hợp lệ | Accuracy | Fact coverage | Recall@5 | Citation acc | Latency TB (s) | Câu lỗi (không tính) |")
    L.append("|---|---|---|---|---|---|---|---|")
    summary = {}
    for s in systems:
        rs = [by[s][i] for i in sorted(valid[s])]
        summary[s] = {
            "valid": len(rs), "total": len(by[s]),
            "accuracy": mean([float(r["correct"]) for r in rs]),
            "fact_coverage": mean([r["fact_coverage"] for r in rs]),
            "recall@5": mean([r["recall@5"] for r in rs]),
            "citation_acc": mean([r["citation_acc"] for r in rs]),
            "latency_s": mean([r["latency_s"] for r in rs]),
            "invalid": len(by[s]) - len(rs),
        }
        m = summary[s]
        L.append(f"| {s} | {m['valid']}/{m['total']} | {fmt(m['accuracy'])} | {fmt(m['fact_coverage'])} | {fmt(m['recall@5'])} | "
                 f"{fmt(m['citation_acc'])} | {fmt(m['latency_s'], False)} | {m['invalid']} |")
    L.append("\nCâu lỗi hệ thống hoặc lỗi judge (503, 429...) **không** được tính là sai; chạy lại với `--resume` để bù. "
             "Recall@5 và Citation acc là `n/a` với hệ thống không truy xuất (LLM thuần). "
             "Citation acc chỉ tính trên các câu có trích dẫn.\n")

    L.append("## So sánh cặp với baseline\n")
    pairwise = {}
    for s in systems:
        if s == baseline:
            continue
        common = [i for i in ids if i in valid[s] and i in valid[baseline]]
        if not common:
            L.append(f"**{s} so với {baseline}**: không có câu nào hợp lệ ở cả hai hệ thống.\n")
            continue
        a_ = [by[s][i]["correct"] for i in common]
        b_ = [by[baseline][i]["correct"] for i in common]
        only_s = sum(x and not y for x, y in zip(a_, b_))
        only_b = sum(y and not x for x, y in zip(a_, b_))
        both = sum(x and y for x, y in zip(a_, b_))
        neither = len(common) - only_s - only_b - both
        diffs = [float(x) - float(y) for x, y in zip(a_, b_)]
        lo, hi = bootstrap_ci(diffs, n_boot, seed)
        p = mcnemar_exact(only_s, only_b)
        pairwise[s] = {"n": len(common), "delta_accuracy": sum(diffs) / len(diffs), "ci95": [lo, hi], "p_value": p,
                       "only_system": only_s, "only_baseline": only_b, "both_correct": both, "both_wrong": neither}
        L.append(f"**{s} so với {baseline}** (trên {len(common)} câu hợp lệ ở cả hai)")
        L.append(f"- Chênh lệch accuracy: {sum(diffs) / len(diffs) * 100:+.1f} điểm % (khoảng tin cậy 95% bootstrap: {lo * 100:+.1f} đến {hi * 100:+.1f})")
        L.append(f"- Chỉ {s} đúng: {only_s} · chỉ {baseline} đúng: {only_b} · cả hai đúng: {both} · cả hai sai: {neither}")
        L.append(f"- Kiểm định dấu chính xác (McNemar): p = {p:.3f}")
        if p >= 0.05:
            L.append("- Chênh lệch chưa đủ bằng chứng thống kê với cỡ mẫu này.")
        L.append("")

    cats = sorted({r["category"] for r in rows})
    if len(cats) > 1:
        L.append("## Accuracy theo loại câu hỏi\n")
        L.append("| Loại | n | " + " | ".join(systems) + " |")
        L.append("|---|---|" + "---|" * len(systems))
        for c in cats:
            cid = [i for i in ids if by[baseline][i]["category"] == c]
            cells = [fmt(mean([float(by[s][i]["correct"]) for i in cid if i in valid[s]])) for s in systems]
            L.append(f"| {c or '(trống)'} | {len(cid)} | " + " | ".join(cells) + " |")
        L.append("")

    L.append("## Nguyên nhân câu sai hoặc trích dẫn sai\n")
    for s in systems:
        L.append(f"- {s}: {dict(Counter(r['cause'] for r in by[s].values()))}")
    L.append("\nGhi chú: câu đúng nhưng trích dẫn sai nằm ở `citation_error`. Accuracy do LLM judge chấm, "
             "cần đối chiếu thủ công mẫu trong `audit.csv` trước khi tin con số.")
    return "\n".join(L) + "\n", summary, pairwise


def mock_systems(names):
    def make(name):
        def fn(q, topic=None):
            ok = (hash((name, q)) % 10) < {"llm_only": 4, "rag_basic": 7, "rag_hybrid_rerank": 9}.get(name, 5)
            docs = ["a.pdf", "b.pdf"] if name != "llm_only" else []
            return {"answer": "OK" if ok else "BAD", "retrieved": docs, "cited": docs[:1]}
        return fn
    return {n: make(n) for n in names}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", type=Path, help="JSONL: id, question, gold_answer, gold_facts, ref_docs, [topic_id, category]")
    ap.add_argument("--systems", nargs="+", default=["llm_only", "rag_basic"],
                    choices=["llm_only", "rag_basic", "rag_hybrid_rerank"])
    ap.add_argument("--baseline", help="Hệ thống làm mốc (mặc định: hệ thống đầu tiên)")
    ap.add_argument("--limit", type=int, help="Chỉ chạy N câu đầu để thử")
    ap.add_argument("--audit", type=int, default=10, help="Số câu xuất ra audit.csv để chấm tay")
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--resume", action="store_true", help="Dùng lại các kết quả hợp lệ trong results.jsonl, chỉ chạy lại câu lỗi/chưa chạy")
    ap.add_argument("--delay", type=float, default=0.0, help="Nghỉ N giây sau mỗi câu để tránh vượt giới hạn tốc độ API")
    ap.add_argument("--mock", action="store_true", help="Chạy thử khung báo cáo với dữ liệu giả, không gọi RAG/LLM")
    a = ap.parse_args()
    baseline = a.baseline or a.systems[0]
    if baseline not in a.systems:
        ap.error("--baseline phải nằm trong --systems")

    questions = load(a.dataset)

    def ready(q):
        refs = [x for x in q.get("ref_docs") or [] if x.strip() and "[TODO" not in x]
        facts = [x for x in q.get("gold_facts") or [] if x.strip() and "[TODO" not in x]
        return bool((q.get("gold_answer") or "").strip() and "[TODO" not in q["gold_answer"] and refs and facts)

    skipped = [q["id"] for q in questions if not ready(q)]
    if skipped:
        print(f"Bỏ qua {len(skipped)} câu chưa đủ gold_answer/gold_facts/ref_docs: {', '.join(skipped)}")
    questions = [q for q in questions if ready(q)]
    drafts = [q["id"] for q in questions if q.get("gold_status") == "draft_unverified"]
    if drafts:
        print(f"Cảnh báo: {len(drafts)} câu chạy với gold còn ở trạng thái draft_unverified: {', '.join(drafts)}")
    if a.limit:
        questions = questions[: a.limit]
    if not questions:
        sys.exit("Không có câu hỏi hợp lệ để chạy.")

    if a.mock:
        systems = mock_systems(a.systems)
        from types import SimpleNamespace
        judge = lambda q, out: SimpleNamespace(  # noqa: E731
            correct=out["answer"] == "OK", facts_covered=len(q["gold_facts"]) if out["answer"] == "OK" else 0, reason="mock")
    else:
        from adapters import SYSTEMS
        systems = {n: SYSTEMS[n] for n in a.systems}
        judge = make_judge(False)

    a.output_dir.mkdir(parents=True, exist_ok=True)
    results_path = a.output_dir / "results.jsonl"
    ids_now = {q["id"] for q in questions}
    done = {}
    if a.resume and results_path.exists():
        for line in results_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r.get("valid", True) and r["system"] in systems and r["id"] in ids_now:
                    done[(r["system"], r["id"])] = r
        print(f"--resume: dùng lại {len(done)} kết quả hợp lệ từ {results_path}")

    rows = []

    def save():
        results_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

    for name, fn in systems.items():
        print(f"Chạy {name} ({len(questions)} câu)...")
        run_system(name, fn, questions, judge, rows, done, save, a.delay)
    save()
    report, summary, pairwise = build_report(rows, list(systems), baseline, a.bootstrap, a.seed)
    (a.output_dir / "report.md").write_text(report, encoding="utf-8")
    (a.output_dir / "summary.json").write_text(
        json.dumps({"summary": summary, "pairwise": pairwise}, ensure_ascii=False, indent=2), encoding="utf-8")

    rng = random.Random(a.seed)
    sample = rng.sample(rows, min(a.audit, len(rows)))
    with (a.output_dir / "audit.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["system", "id", "judge_correct", "judge_reason", "answer", "human_correct (điền tay)"])
        for r in sample:
            w.writerow([r["system"], r["id"], r["correct"], r["judge_reason"], r["answer"], ""])
    print("\n" + report)
    print(f"Đã ghi kết quả vào {a.output_dir}/ (results.jsonl, report.md, summary.json, audit.csv)")


if __name__ == "__main__":
    main()
