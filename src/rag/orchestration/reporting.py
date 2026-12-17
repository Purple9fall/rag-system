"""Render only saved evidence and measured values into an auditable report."""
import json


def write_report(store, state):
    def block(value):
        return "```json\n" + json.dumps(value, ensure_ascii=False, indent=2) + "\n```\n"

    title = "# MMI 2×2 — Mô phỏng thủ công" if state.manual_simulation else "# MMI 2×2 — Multi-agent design run"
    lines = [title, f"Run: {state.run_id}",
             f"Status: **{state.status}**", "## Yêu cầu", state.request,
             "## CTKT", block(state.requirements.model_dump() if state.requirements else {}),
             "## Thiết kế và nguồn tham số", block(state.candidate.model_dump() if state.candidate else {}),
             "## Cấu hình thực gửi", block(state.parameters),
             "## Truy vấn RAG", block(state.retrieval_queries), "## Bằng chứng"]
    for e in state.evidence:
        lines += [f"### {e.evidence_id}", f"File: {e.file_name}; doc: {e.doc_id}; chunk: {e.chunk_index}",
                  f"Scope: {e.content_scope}; DOI: {e.doi or 'unknown'}", e.text]
    lines += ["## Kết quả solver", f"Job: {state.job_id or 'not submitted'}",
              "Không coi job thành công là thiết kế đạt CTKT.",
              "## Đánh giá bằng code", block(state.evaluation),
              "## Giải thích kết quả", state.explanation or "Chưa có giải thích.",
              "## Thông tin cần bổ sung", block(state.questions),
              "## Lỗi", block(state.errors),
              "## Artifact", block(state.local_artifacts), block(state.artifact_errors),
              "## Sử dụng", block({"llm_calls": state.llm_calls, "retrievals": state.retrievals,
                                    "jobs_submitted": state.jobs_submitted}),
              "## Giới hạn", "Mô hình 2D; chưa chứng nhận hội tụ hoặc thiết kế chế tạo. "
              "Bằng chứng truy xuất và kết quả mô phỏng được lưu riêng trong state.json."]
    (store.folder / "report.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
