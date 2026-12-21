"""Chạy vòng kín thiết kế MMI 2x2 (RAG -> đề xuất -> mô phỏng -> đánh giá).

Chạy offline hoàn toàn (không DB, không LLM, mô hình tổng hợp):
    python scripts/lc_design.py --backend synthetic --no-retrieval

Dùng RAG thật + LLM cố vấn, mô phỏng tổng hợp:
    python scripts/lc_design.py --backend synthetic --llm

Dùng Meep trên máy Windows, có người duyệt trước mỗi lần mô phỏng:
    python scripts/lc_design.py --backend meep --human-approval
"""
import argparse
import json
import uuid

from rag.orchestration.design_graph import build_design_graph, initial_state, run_design, save_run
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.retriever import FunnelRetriever, NullRetriever


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--backend", choices=["synthetic", "meep"], default=None, help="Mặc định theo EDA_BACKEND trong .env")
    p.add_argument("--max-iter", type=int, default=None)
    p.add_argument("--max-el", type=float, default=1.0, help="Excess loss tối đa (dB)")
    p.add_argument("--max-imb", type=float, default=1.0, help="Imbalance tối đa (dB)")
    p.add_argument("--min-bw", type=float, default=None, help="Băng thông tối thiểu (nm)")
    p.add_argument("--center", type=float, default=1.55, help="Bước sóng trung tâm (µm)")
    p.add_argument("--span", type=float, default=0.1, help="Dải bước sóng quét (µm)")
    p.add_argument("--core-index", type=float, default=2.85, help="Chiết suất lõi hiệu dụng 2D (giả định)")
    p.add_argument("--cladding-index", type=float, default=1.444)
    p.add_argument("--wg-width-nm", type=float, default=500.0)
    p.add_argument("--num-wavelengths", type=int, default=7)
    p.add_argument("--width", type=float, default=4.0, help="Độ rộng MMI (µm)")
    p.add_argument("--interference", choices=["paired", "general"], default="paired")
    p.add_argument("--no-retrieval", action="store_true", help="Bỏ truy xuất tài liệu (không cần Postgres/Qdrant)")
    p.add_argument("--llm", action="store_true", help="Bật LLM cố vấn (thu hẹp biên) và tóm tắt")
    p.add_argument("--human-approval", action="store_true", help="Dừng hỏi trước mỗi lần mô phỏng")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--output-dir", default="data/processed/design_runs")
    a = p.parse_args()

    from rag.orchestration.config import load_lc_settings

    lc = load_lc_settings()
    backend = a.backend or lc.eda_backend
    max_iter = a.max_iter if a.max_iter is not None else lc.max_iterations
    if max_iter < 1:
        p.error("--max-iter must be positive")
    rag_settings = funnel = None
    if not a.no_retrieval or backend == "meep":
        from rag.config import load_settings

        rag_settings = load_settings()
    if not a.no_retrieval:
        from rag.factory import build_funnel

        try:
            funnel = build_funnel(rag_settings)
        except Exception as exc:
            print(f"Khởi tạo retrieval lỗi ({type(exc).__name__}); chạy với công thức giải tích.")

    from rag.orchestration.eda.simulators import MeepMMI2x2Simulator, SyntheticMMISimulator

    simulator = MeepMMI2x2Simulator(settings=rag_settings) if backend == "meep" else SyntheticMMISimulator(interference=a.interference)
    retriever = NullRetriever() if funnel is None else FunnelRetriever(funnel=funnel, k=lc.top_k)
    llm = None
    if a.llm:
        from rag.orchestration.llm import build_chat_model

        llm = build_chat_model(lc)

    spec = DesignSpec(max_excess_loss_db=a.max_el, max_imbalance_db=a.max_imb, min_bandwidth_nm=a.min_bw,
                      center_wavelength_um=a.center, wavelength_span_um=a.span, interference=a.interference)
    spec.device.update(mmi_width_um=a.width, core_index=a.core_index, cladding_index=a.cladding_index,
                       wg_width_nm=a.wg_width_nm, num_wavelengths=a.num_wavelengths)
    graph = build_design_graph(retriever=retriever, simulator=simulator, llm=llm, max_iterations=max_iter,
                               seed=a.seed, human_approval=a.human_approval)
    recursion = 4 * max_iter + 12

    if not a.human_approval:
        state = run_design(graph, spec, recursion_limit=recursion)
    else:
        cfg = {"configurable": {"thread_id": uuid.uuid4().hex[:8]}, "recursion_limit": recursion}
        graph.invoke(initial_state(spec), cfg)
        while graph.get_state(cfg).next:
            snap = graph.get_state(cfg).values
            print(f"\nLượt {snap['iteration']}: ứng viên {json.dumps(snap['candidate'], ensure_ascii=False)}")
            if input(f"Chạy mô phỏng bằng '{simulator.name}'? [y/N] ").strip().lower() != "y":
                state = graph.get_state(cfg).values
                state["status"] = "aborted"
                from rag.orchestration.design_graph import render_report
                state["report"] = render_report(state, simulator.name)
                print("Đã dừng theo yêu cầu.")
                break
            graph.invoke(None, cfg)
        else:
            state = graph.get_state(cfg).values

    out = save_run(state, a.output_dir)
    print(state.get("report") or f"Trạng thái: {state.get('status')} ({len(state.get('history', []))} lượt)")
    print(f"Đã lưu: {out}")


if __name__ == "__main__":
    main()
