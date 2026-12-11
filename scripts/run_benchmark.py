import argparse, json, os, statistics, time
from collections import Counter, defaultdict
from pydantic import BaseModel, Field

K = 5


class Verdict(BaseModel):
    correct: bool = Field(description="Câu trả lời đúng so với đáp án chuẩn")
    facts_covered: int = Field(description="Số ý bắt buộc (gold_facts) có trong câu trả lời")
    reason: str


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def recall_at_k(retrieved, ref_docs, k=K):
    """1 nếu có ít nhất 1 tài liệu chuẩn nằm trong top-k; None nếu hệ thống không truy xuất."""
    if not retrieved:
        return None
    return float(any(d in set(ref_docs) for d in retrieved[:k]))


def citation_accuracy(cited, retrieved, ref_docs):
    """Tỉ lệ trích dẫn hợp lệ: có trong tập đã truy xuất VÀ thuộc tài liệu chuẩn."""
    if not cited:
        return None
    ok = [c for c in cited if c in set(retrieved) and c in set(ref_docs)]
    return len(ok) / len(cited)


def make_judge(mock):
    if mock:
        return lambda q, out: Verdict(correct=True, facts_covered=len(q["gold_facts"]), reason="mock")
    from langchain.chat_models import init_chat_model
    judge = init_chat_model(os.getenv("JUDGE_MODEL", "claude-sonnet-4-6"), model_provider=os.getenv("JUDGE_PROVIDER", "anthropic")).with_structured_output(Verdict)

    def run(q, out):
        return judge.invoke(
            "Chấm câu trả lời so với đáp án chuẩn. Chỉ dựa vào đáp án chuẩn và các ý bắt buộc, không dùng kiến thức ngoài.\n"
            f"Câu hỏi: {q['question']}\nĐáp án chuẩn: {q['gold_answer']}\n"
            f"Ý bắt buộc: {q['gold_facts']}\nCâu trả lời: {out['answer']}")
    return run


def error_cause(rec, ret, correct, cit):
    if correct and (cit is None or cit >= 0.95):
        return "ok"
    if ret == 0.0:
        return "retrieval_miss"      # tài liệu chuẩn không vào top-k
    if not correct:
        return "generation_error"    # có tài liệu nhưng trả lời sai
    return "citation_error"          # đúng nhưng trích dẫn sai


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default="questions.jsonl")
    ap.add_argument("--systems", nargs="+", default=["llm_only", "rag_basic", "rag_hybrid_rerank"])
    ap.add_argument("--out", default="results.jsonl")
    ap.add_argument("--mock", action="store_true", help="chạy thử khung, không gọi LLM/RAG thật")
    a = ap.parse_args()

    if a.mock:
        def fake(q, topic=None):
            return {"answer": "mock", "retrieved": [], "cited": []}
        systems = {n: fake for n in a.systems}
    else:
        from adapters import SYSTEMS
        systems = {n: SYSTEMS[n] for n in a.systems}

    judge = make_judge(a.mock)
    qs = load(a.questions)
    rows = []
    for name, fn in systems.items():
        for q in qs:
            t = time.time()
            try:
                out = fn(q["question"], q.get("topic_id"))
                err = None
            except Exception as e:
                out, err = {"answer": "", "retrieved": [], "cited": []}, repr(e)
            v = judge(q, out)
            ret = recall_at_k(out["retrieved"], q["ref_docs"])
            cit = citation_accuracy(out["cited"], out["retrieved"], q["ref_docs"])
            rows.append({
                "system": name, "id": q["id"], "category": q["category"],
                "correct": v.correct, "facts": f"{v.facts_covered}/{len(q['gold_facts'])}",
                "recall@5": ret, "citation_acc": cit,
                "cause": error_cause(None, ret, v.correct, cit) if not err else "system_error",
                "latency_s": round(time.time() - t, 2), "error": err,
                "answer": out["answer"], "judge_reason": v.reason,
            })
    with open(a.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(statistics.mean(xs), 3) if xs else "n/a"

    print(f"\n{'system':<20}{'accuracy':>10}{'recall@5':>10}{'cite_acc':>10}{'latency':>9}")
    by = defaultdict(list)
    for r in rows:
        by[r["system"]].append(r)
    for s, rs in by.items():
        print(f"{s:<20}{mean([float(r['correct']) for r in rs]):>10}"
              f"{mean([r['recall@5'] for r in rs]):>10}"
              f"{mean([r['citation_acc'] for r in rs]):>10}"
              f"{mean([r['latency_s'] for r in rs]):>9}")
    print("\nPhân tích nguyên nhân lỗi:")
    for s, rs in by.items():
        print(f"  {s}: {dict(Counter(r['cause'] for r in rs))}")


if __name__ == "__main__":
    main()
