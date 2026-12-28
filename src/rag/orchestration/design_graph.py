"""Vòng kín thiết kế MMI 2x2 bằng LangGraph.

retrieve -> plan -> propose -> check -> simulate -> evaluate --(chưa đạt)--> propose
                                   \\--(vi phạm)--> propose        \\--(đạt/hết lượt)--> write_report

Phân vai: LLM (tuỳ chọn) chỉ làm cố vấn thu hẹp biên tìm kiếm dựa trên bằng chứng và viết tóm tắt.
Việc chọn điểm, kiểm ràng buộc, chạy mô phỏng và chấm đạt/không đạt đều tất định.
"""
from __future__ import annotations

import json
from importlib.metadata import version, PackageNotFoundError
import operator
import time
from dataclasses import asdict
from uuid import uuid4
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .eda.constraints import FabConstraints, check_candidate
from .eda.formulas import estimate_mmi
from .eda.proposer import clip_to_bounds
from .eda.optimizer import OptimizerConfig, propose as propose_candidate
from .eda.spec import DesignSpec, evaluate_spec
from .knowledge_agent import message_text
from .errors import redact

TERMINAL = {"passed", "exhausted", "failed_constraints", "simulator_error", "optimizer_error"}
MAX_INVALID = 3
MAX_SIM_FAILURES = 2
EVIDENCE_LIMIT = 8


class DesignState(TypedDict, total=False):
    requirements: dict
    spec: dict
    optimizer: dict
    proposal: dict
    run_metadata: dict
    start: dict
    bounds: dict
    evidence: list[dict]
    advice: dict
    candidate: dict
    constraint_violations: list[str]
    last_result: dict
    history: Annotated[list[dict], operator.add]
    warnings: Annotated[list[str], operator.add]
    iteration: int
    invalid_streak: int
    sim_failures: int
    best: dict
    status: str
    report: str


class DesignAdvice(BaseModel):
    """Đầu ra có cấu trúc của LLM cố vấn."""

    bound_overrides: dict[str, list[float]] = Field(
        default_factory=dict, description="Biên [min, max] mới cho mmi_length_um/input_offset_um/output_offset_um"
    )
    risks: list[str] = Field(default_factory=list)
    rationale: str = ""
    used_evidence: list[str] = Field(default_factory=list, description="Mã bằng chứng, ví dụ E1")


def build_queries(spec: dict) -> list[str]:
    return [
        "multimode interference MMI coupler 2x2 beat length width self-imaging design equation",
        "MMI coupler excess loss imbalance bandwidth fabrication tolerance width length",
        "MMI access waveguide port position taper excess loss",
    ]


def full_params(spec: dict, candidate: dict) -> dict:
    """Ghép tham số tự do với phần thiết bị và dải bước sóng cố định thành tham số cho simulator."""
    half = spec["wavelength_span_um"] / 2
    return {
        **spec["device"], **candidate,
        "wavelength_min_um": round(spec["center_wavelength_um"] - half, 6),
        "wavelength_max_um": round(spec["center_wavelength_um"] + half, 6),
    }


def initial_state(spec: DesignSpec) -> dict:
    return {"spec": asdict(spec), "iteration": 0, "status": "running", "history": [], "warnings": []}


def _compact(metrics: dict) -> dict:
    return {k: v for k, v in metrics.items() if k != "spectrum"}


def render_report(state: dict, simulator_name: str, summary: str = "") -> str:
    spec, hist, best = state["spec"], state.get("history", []), state.get("best")
    lines = [
        "# Báo cáo vòng thiết kế MMI 2x2", "",
        f"- Trạng thái: **{state.get('status')}** · simulator: `{simulator_name}` · số lượt: {state.get('iteration', 0)}",
        f"- Optimizer: `{state.get('optimizer', {}).get('method', 'random')}` · metric scope: `{spec.get('metric_scope', 'center')}`",
        "- Mục tiêu: J = max độ vi phạm chuẩn hóa; J ≤ 1 tương ứng mọi yêu cầu đạt. Các giá trị phổ là tại mẫu đã quét.",
        f"- Yêu cầu: excess loss ≤ {spec['max_excess_loss_db']} dB, imbalance ≤ {spec['max_imbalance_db']} dB"
        + (f", băng thông ≥ {spec['min_bandwidth_nm']} nm" if spec.get("min_bandwidth_nm") is not None else "")
        + f" tại {spec['center_wavelength_um']} µm", "",
        "## Lịch sử", "", "| Lượt | Trạng thái | L (µm) | offset vào (µm) | offset ra (µm) | EL (dB) | Imb (dB) | J | Đề xuất | Đạt |", "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for h in hist:
        p, m = h.get("params", {}), h.get("metrics") or {}
        suffix = "_worst" if spec.get("metric_scope") == "band" else ""
        lines.append(
            f"| {h['iteration']} | {h['status']} | {p.get('mmi_length_um', 0):.3f} | {p.get('input_offset_um', 0):.3f} "
            f"| {p.get('output_offset_um', 0):.3f} | {m.get('excess_loss_db' + suffix, '–')} | {m.get('imbalance_db' + suffix, '–')} | "
            f"{format(h['objective'], '.5g') if h.get('objective') is not None else '–'} | {(h.get('proposal') or {}).get('phase', '–')} | "
            f"{'có' if (h.get('evaluation') or {}).get('passed') else 'không'} |"
        )
    lines += ["", "## Thiết kế tốt nhất"]
    if best:
        lines += ["", "```json", json.dumps({"params": best["params"], "metrics": _compact(best["metrics"])}, ensure_ascii=False, indent=2), "```"]
    else:
        lines += ["", "Chưa có lượt mô phỏng hợp lệ."]
    if best:
        lines += ["", "## Các chỉ tiêu tại khoảng đánh giá được chọn", "", "| Metric | Giá trị | Ngưỡng | Đạt |", "|---|---|---|---|"]
        for check in best['evaluation']['checks']:
            lines.append(f"| {check['name']} | {check['value']:.5g} | {check['limit']} | {check['ok']} |")
        lines.append(f"Khoảng chọn (µm): {best['evaluation'].get('selected_interval_um', 'theo scope')}")
    ev = state.get("evidence") or []
    lines += ["", "## Bằng chứng truy xuất", ""]
    lines += [f"- [{e['ref']}] {e['file_name']} (chunk {e['chunk_index']}, {e['scope']})" for e in ev] or ["- (không có)"]
    adv = state.get("advice") or {}
    if adv.get("rationale") or adv.get("risks"):
        lines += ["", "## Ghi chú của LLM cố vấn", "", adv.get("rationale", "")] + [f"- Rủi ro: {r}" for r in adv.get("risks", [])]
    if summary:
        lines += ["", "## Tóm tắt", "", summary]
    warn = list(state.get("warnings", []))
    sim_warn = next((h["meta"]["warning"] for h in hist if (h.get("meta") or {}).get("warning")), None)
    if sim_warn:
        warn.append(sim_warn)
    lines += ["", "## Giới hạn và cảnh báo", ""] + [f"- {w}" for w in dict.fromkeys(warn)]
    lines.append("- Kết quả chưa phải sign-off: cần kiểm tra hội tụ lưới/PML và đối chiếu 3D trước khi dùng.")
    return "\n".join(lines) + "\n"


def build_design_graph(
    *,
    retriever: Any,
    simulator: Any,
    llm: Any = None,
    constraints: FabConstraints | None = None,
    max_iterations: int = 8,
    seed: int = 0,
    human_approval: bool = False,
    checkpointer: Any = None,
    optimizer: OptimizerConfig | None = None,
    stop_on_pass: bool = True,
):
    if max_iterations < 1:
        raise ValueError("max_iterations must be positive")
    constraints = constraints or FabConstraints()
    optimizer = optimizer or OptimizerConfig(seed=seed)
    versions = {}
    for package in ("botorch", "gpytorch", "torch", "langgraph", "rag-system"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            pass

    def retrieve(state: DesignState) -> dict:
        evidence, seen, warnings = [], set(), []
        for query in build_queries(state["spec"]):
            try:
                docs = retriever.invoke(query)
            except Exception as exc:  # noqa: BLE001 - mất kết nối DB không được làm hỏng cả vòng thiết kế
                warnings.append(f"Truy xuất tài liệu lỗi ({type(exc).__name__}): {redact(exc)}")
                break
            for d in docs:
                key = (d.metadata.get("file_name"), d.metadata.get("chunk_index"))
                unique = d.metadata.get("chunk_id") or key
                if unique in seen or len(evidence) >= EVIDENCE_LIMIT:
                    continue
                seen.add(unique)
                evidence.append({
                    "ref": f"E{len(evidence) + 1}", "file_name": key[0], "chunk_index": key[1],
                    "scope": d.metadata.get("content_scope", "unknown"), "text": d.page_content[:600],
                })
        if not evidence and not warnings:
            warnings.append("Không truy xuất được bằng chứng nào; thiết kế chỉ dựa trên công thức giải tích.")
        return {"evidence": evidence, "warnings": warnings}

    def plan(state: DesignState) -> dict:
        spec = state["spec"]
        dev = spec["device"]
        wl_c = spec["center_wavelength_um"]
        est = estimate_mmi(dev["mmi_width_um"], dev["core_index"], wl_c, dev.get("cladding_index"),
                           spec["n_images"], spec["interference"])
        start = {
            "mmi_length_um": est["mmi_length_um"], "input_offset_um": est["port_offset_um"],
            "output_offset_um": est["port_offset_um"],
        }
        start["mmi_width_um"] = dev["mmi_width_um"]
        bounds = {
            "mmi_width_um": [max(1.2, dev["mmi_width_um"]*.75), min(constraints.max_mmi_width_um, dev["mmi_width_um"]*1.25)],
            "mmi_length_um": [0.5 * est["mmi_length_um"], 1.5 * est["mmi_length_um"]],
            "input_offset_um": [0.5 * est["port_offset_um"], 1.5 * est["port_offset_um"]],
            "output_offset_um": [0.5 * est["port_offset_um"], 1.5 * est["port_offset_um"]],
        }
        # Intersect analytic bounds with the geometry/API limits before optimization.
        wg = dev["wg_width_nm"] / 1000
        feasible = {
            "mmi_length_um": (2.0, min(300.0, constraints.max_mmi_length_um)),
            "input_offset_um": (max(0.100001, (wg + max(.1, constraints.min_port_gap_um)) / 2), min(20., (dev["mmi_width_um"] - wg) / 2)),
            "output_offset_um": (max(0.100001, (wg + max(.1, constraints.min_port_gap_um)) / 2), min(20., (dev["mmi_width_um"] - wg) / 2)),
        }
        for key, (lo, hi) in feasible.items():
            pair = [max(bounds[key][0], lo), min(bounds[key][1], hi)]
            if pair[0] < pair[1]:
                bounds[key] = pair
        warnings, advice = [], {}
        if llm is not None and state.get("evidence"):
            try:
                advice = _advise(llm, spec, est, bounds, state["evidence"])
                for key, pair in advice.get("bound_overrides", {}).items():
                    if key not in bounds or len(pair) != 2 or not pair[0] < pair[1]:
                        warnings.append(f"Bỏ qua biên LLM đề xuất không hợp lệ cho {key}: {pair}")
                        continue
                    lo, hi = max(bounds[key][0], pair[0]), min(bounds[key][1], pair[1])
                    if lo < hi:
                        bounds[key] = [lo, hi]
                    else:
                        warnings.append(f"Biên LLM đề xuất cho {key} nằm ngoài biên an toàn; giữ biên mặc định.")
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"LLM cố vấn lỗi ({type(exc).__name__}); dùng biên mặc định.")
        return {
            "start": full_params(spec, clip_to_bounds(start, bounds)), "bounds": bounds, "advice": advice, "warnings": warnings,
            "iteration": 0, "invalid_streak": 0, "sim_failures": 0, "status": "running",
            "optimizer": optimizer.to_dict(),
            "run_metadata": {"simulator": getattr(simulator, "name", "unknown"),
                             "solver_target": getattr(getattr(simulator, "settings", None), "eda_target", None),
                             "max_iterations": max_iterations, "constraints": asdict(constraints), "versions": versions},
        }

    def propose(state: DesignState) -> dict:
        try:
            cand, metadata = propose_candidate(state.get("history", []), state["start"], state["bounds"],
                                                state["iteration"], optimizer)
            return {"candidate": cand, "proposal": metadata}
        except Exception as exc:
            return {"status": "optimizer_error", "warnings": [f"Optimizer stopped: {redact(exc)}"]}

    def check(state: DesignState) -> dict:
        cand, it = state["candidate"], state["iteration"]
        violations = check_candidate(cand, constraints)
        if not violations:
            return {"invalid_streak": 0, "constraint_violations": []}
        streak = state.get("invalid_streak", 0) + 1
        out: dict = {
            "history": [{"iteration": it, "params": cand, "proposal": state.get("proposal"), "status": "rejected", "violations": violations, "objective": None}],
            "iteration": it + 1, "invalid_streak": streak, "constraint_violations": violations,
        }
        if streak >= MAX_INVALID:
            out["status"] = "failed_constraints"
        elif it + 1 >= max_iterations:
            out["status"] = "exhausted"
        return out

    def simulate(state: DesignState) -> dict:
        try:
            result = simulator.simulate(state["candidate"])
        except Exception as exc:  # noqa: BLE001
            result = {"status": "failed", "metrics": None, "meta": {}, "error": f"{type(exc).__name__}: {redact(exc)}"}
        if result.get("status") == "ok":
            try:
                evaluate_spec(result["metrics"], state["spec"])
            except (KeyError, ValueError, TypeError) as exc:
                result = {"status": "failed", "metrics": None, "meta": result.get("meta", {}),
                          "error": f"Invalid metrics: {redact(exc)}"}
        return {"last_result": result}

    def evaluate(state: DesignState) -> dict:
        res, cand, it = state["last_result"], state["candidate"], state["iteration"]
        if res["status"] != "ok":
            fails = state.get("sim_failures", 0) + 1
            out: dict = {
                "history": [{"iteration": it, "params": cand, "proposal": state.get("proposal"), "status": "failed", "error": res.get("error"), "meta": res.get("meta"), "objective": None}],
                "iteration": it + 1, "sim_failures": fails,
            }
            if (res.get("meta") or {}).get("stop_retry") or fails >= MAX_SIM_FAILURES:
                out["status"] = "simulator_error"
            elif it + 1 >= max_iterations:
                out["status"] = "exhausted"
            return out
        ev = evaluate_spec(res["metrics"], state["spec"])
        entry = {"iteration": it, "params": cand, "proposal": state.get("proposal"), "status": "ok", "metrics": res["metrics"],
                 "evaluation": ev, "objective": ev["objective"], "meta": res.get("meta")}
        best = state.get("best")
        if best is None or (ev["passed"], -ev["objective"]) > (best["evaluation"]["passed"], -best["objective"]):
            best = entry
        status = ("passed" if best["evaluation"]["passed"] else "exhausted") if it + 1 >= max_iterations else ("passed" if ev["passed"] and stop_on_pass else "running")
        return {"history": [entry], "best": best, "iteration": it + 1, "sim_failures": 0, "status": status}

    def write_report(state: DesignState) -> dict:
        summary = ""
        if llm is not None:
            try:
                facts = {"status": state.get("status"), "best": state.get("best"), "iterations": state.get("iteration")}
                msg = llm.invoke([
                    ("system", "Tóm tắt kết quả thiết kế bằng tiếng Việt trong tối đa 5 câu. Chỉ dùng số trong dữ liệu, "
                               "không thêm số hay nguồn mới, nêu rõ nếu chưa đạt yêu cầu."),
                    ("human", json.dumps(facts, ensure_ascii=False, default=str)),
                ])
                summary = message_text(msg.content).strip()
            except Exception as exc:  # noqa: BLE001
                summary = f"(Không tạo được tóm tắt bằng LLM: {type(exc).__name__})"
        return {"report": render_report(dict(state), getattr(simulator, "name", "?"), summary)}

    def after_check(state: DesignState) -> str:
        if state.get("status") in TERMINAL:
            return "write_report"
        return "propose" if state.get("constraint_violations") else "simulate"

    def after_evaluate(state: DesignState) -> str:
        return "write_report" if state.get("status") in TERMINAL else "propose"

    g = StateGraph(DesignState)
    for name, fn in [("retrieve", retrieve), ("plan", plan), ("propose", propose), ("check", check),
                     ("simulate", simulate), ("evaluate", evaluate), ("write_report", write_report)]:
        g.add_node(name, fn)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "plan")
    g.add_edge("plan", "propose")
    g.add_conditional_edges("propose", lambda s: "write_report" if s.get("status") in TERMINAL else "check")
    g.add_conditional_edges("check", after_check, {"simulate": "simulate", "propose": "propose", "write_report": "write_report"})
    g.add_edge("simulate", "evaluate")
    g.add_conditional_edges("evaluate", after_evaluate, {"propose": "propose", "write_report": "write_report"})
    g.add_edge("write_report", END)
    if human_approval and checkpointer is None:
        checkpointer = InMemorySaver()
    return g.compile(checkpointer=checkpointer, interrupt_before=["simulate"] if human_approval else None)


def _advise(llm: Any, spec: dict, est: dict, bounds: dict, evidence: list[dict]) -> dict:
    ev_text = "\n\n".join(
        f"[{e['ref']}] {e['file_name']} ({'CHỈ ABSTRACT' if e['scope'] == 'abstract_only' else e['scope']})\n{e['text']}"
        for e in evidence
    )
    prompt = [
        ("system", "Bạn là kỹ sư thiết kế MMI. Dựa CHỈ trên bằng chứng được cho và ước lượng giải tích, đề xuất thu hẹp biên "
                   "tìm kiếm (chỉ thu hẹp, không mở rộng) và nêu rủi ro. Đoạn CHỈ ABSTRACT không đủ làm bằng chứng cho thông số "
                   "cụ thể. Không bịa số; không chắc thì để bound_overrides rỗng."),
        ("human", f"Yêu cầu: {json.dumps(spec, ensure_ascii=False)}\nƯớc lượng giải tích: {json.dumps(est)}\n"
                  f"Biên hiện tại: {json.dumps(bounds)}\n\nBằng chứng:\n{ev_text}"),
    ]
    from .config import load_lc_settings
    if load_lc_settings().structured_method == 'prompt':
        prompt[0] = ('system', prompt[0][1] + '\nReturn ONLY JSON matching this schema: ' + json.dumps(DesignAdvice.model_json_schema()))
        response = message_text(llm.invoke(prompt).content).strip()
        if '</think>' in response: response=response.split('</think>')[-1].strip()
        if response.startswith('```'): response='\n'.join(response.splitlines()[1:-1])
        return DesignAdvice.model_validate_json(response).model_dump()
    out = llm.with_structured_output(DesignAdvice).invoke(prompt)
    return out.model_dump() if hasattr(out, "model_dump") else dict(out)


def run_design(graph: Any, spec: DesignSpec, *, thread_id: str | None = None, recursion_limit: int = 80) -> dict:
    config: dict = {"recursion_limit": recursion_limit}
    if thread_id:
        config["configurable"] = {"thread_id": thread_id}
    return graph.invoke(initial_state(spec), config)


def save_run(state: dict, out_dir: str | Path, *, folder: Path | None = None) -> Path:
    path = folder or Path(out_dir) / (time.strftime("%Y%m%d-%H%M%S") + "_mmi-2x2_" + uuid4().hex[:8])
    path.mkdir(parents=True, exist_ok=True)
    (path / "history.json.tmp").write_text(json.dumps(
        {k: state.get(k) for k in ("spec", "status", "best", "history", "evidence", "advice", "warnings", "candidate", "bounds", "iteration", "optimizer", "proposal", "run_metadata", "last_result", "requirements")},
        ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (path / "history.json.tmp").replace(path / "history.json")
    if state.get("report"):
        (path / "report.md").write_text(state["report"], encoding="utf-8")
    return path
