"""Chạy thiết kế từ CTKT do người dùng cung cấp và xác nhận.

Ví dụ:
    python scripts/lc_design.py --request "Thiết kế MMI 2x2 chia đều tại 1550 nm" --backend synthetic --no-retrieval --max-iter 1

CLI nhận CTKT và tùy chọn vận hành. Spec được tạo bởi bước intake sau khi
trích xuất, kiểm tra, bổ sung phần thiếu và xác nhận; CLI không tự đặt ngưỡng.
Riêng controller supervisor dùng profile SiN350 đã cho phép giả định: trích xuất
metric có trích dẫn, giữ các giá trị profile cho phần không được người dùng ghi rõ.
"""
import argparse
import json

from rag.orchestration.session import DesignSession
from rag.orchestration.eda.optimizer import OptimizerConfig
from rag.orchestration.retriever import FunnelRetriever, NullRetriever


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source=p.add_mutually_exclusive_group(required=True)
    source.add_argument('--request',help='CTKT bằng ngôn ngữ tự nhiên; hỏi bổ sung và xác nhận trước khi chạy')
    source.add_argument('--request-file',help='File UTF-8 chứa CTKT tự nhiên')
    p.add_argument("--backend", choices=["synthetic", "meep", "meep-sin3d"], default=None, help="meep-sin3d dùng controller supervisor; các backend cũ giữ nguyên")
    p.add_argument("--optimizer", choices=["bayes", "random"], default="bayes")
    p.add_argument('--controller',choices=['supervisor','agents','bo'],default='agents',help='Supervisor delegates tool-wrapped specialists; agents/bo preserve legacy controllers')
    p.add_argument('--profile',help='Nominal SiN350 baseline JSON for supervisor controller')
    p.add_argument('--technology-file',help='TechnologyStack JSON; unresolved mentor fields block physical campaign')
    p.add_argument('--power-scope',choices=['modal','flux'],default='modal')
    p.add_argument("--initial-points", type=int, default=4, help="Số quan sát hợp lệ trước khi fit GP (gồm điểm giải tích)")
    p.add_argument("--resolution", type=int, default=20)
    p.add_argument("--max-iter", type=int, default=None)
    p.add_argument('--stop-on-pass',action='store_true',help='Dừng ở thiết kế đạt đầu tiên')
    p.add_argument("--num-wavelengths", type=int, default=21)
    p.add_argument("--no-retrieval", action="store_true", help="Bỏ truy xuất tài liệu (không cần Postgres/Qdrant)")
    p.add_argument("--llm", action="store_true", help="Bật LLM cố vấn (thu hẹp biên) và tóm tắt")
    p.add_argument("--human-approval", action="store_true", help="Dừng hỏi trước mỗi lần mô phỏng")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--output-dir", default="data/processed/design_runs")
    a = p.parse_args()

    if a.controller=='supervisor':
        if a.backend not in (None,'meep-sin3d'):
            p.error('Supervisor hiện dùng baseline meep-sin3d; không tự fallback sang 2D/synthetic')
        if a.technology_file:
            p.error('Supervisor dùng --profile, không dùng technology-file 2D')
        if a.optimizer!='bayes' or a.initial_points!=4 or a.resolution!=20 or a.num_wavelengths!=21 or a.stop_on_pass or a.power_scope!='modal':
            p.error('Supervisor dùng profile và quyết định của agent; các override BO/mesh/spectral/stop-on-pass cũ không được áp dụng ngầm')
        from pathlib import Path
        from uuid import uuid4
        from .supervisor_cli import main as supervised_main
        forwarded=['--mode','run','--solver-budget',str(10 if a.max_iter is None else a.max_iter),'--seed',str(a.seed),
                   '--output',str(Path(a.output_dir)/('supervised_'+uuid4().hex[:12]))]
        forwarded += ['--request-file',a.request_file] if a.request_file else ['--request',a.request]
        if a.profile:forwarded += ['--profile',a.profile]
        if a.no_retrieval:forwarded += ['--no-retrieval']
        if a.human_approval:forwarded += ['--human-in-the-loop']
        return supervised_main(forwarded)
    if a.backend=='meep-sin3d':
        p.error('meep-sin3d cần --controller supervisor hoặc scripts/sin_design.py')

    from rag.orchestration.config import load_lc_settings

    lc = load_lc_settings()
    backend = a.backend or lc.eda_backend
    max_iter = a.max_iter if a.max_iter is not None else lc.max_iterations
    if a.initial_points < 2:
        p.error("--initial-points must be >= 2")
    if max_iter < 1:
        p.error("--max-iter must be positive")
    from pathlib import Path
    from rag.orchestration.llm import build_chat_model
    from rag.orchestration.requirements import collect_cli
    text=Path(a.request_file).read_text(encoding='utf-8') if a.request_file else a.request
    if not text.strip():p.error('CTKT không được để trống')
    from rag.orchestration.llm import build_agent_models
    agent_models=build_agent_models(lc) if a.controller=='agents' else None
    if a.technology_file:
        from .eda.technology import TechnologyStack
        technology=TechnologyStack.model_validate_json(Path(a.technology_file).read_text())
        if technology.unresolved():p.error('Technology unresolved: '+', '.join(technology.unresolved()))
    else:
        print('Model scope: generic uncalibrated 2D; NOT the mentor SiN stack.')
    intake_llm=agent_models['requirements'] if agent_models else build_chat_model(lc)
    print(f'Campaign: backend={backend}, budget={max_iter}, optimizer={a.optimizer}, seed={a.seed}. Chưa gửi job.')
    from rag.orchestration.grounded_proposals import build_retriever
    result=collect_cli(intake_llm,text,technical={'num_wavelengths':a.num_wavelengths,'resolution':a.resolution},
                       proposal_retriever_factory=None if a.no_retrieval else build_retriever,agent_mode=a.controller=='agents')
    if result is None:
        print('Đã hủy; chưa tạo phiên thiết kế.')
        return
    spec,receipt=result
    if a.technology_file:
        from .eda.technology import apply_technology
        try:apply_technology(spec,receipt,a.technology_file)
        except ValueError as exc:p.error(str(exc))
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

    simulator = MeepMMI2x2Simulator(settings=rag_settings) if backend == "meep" else SyntheticMMISimulator(interference=spec.interference)
    retriever = NullRetriever() if funnel is None else FunnelRetriever(funnel=funnel, k=lc.top_k)
    llm = None
    if a.llm:
        from rag.orchestration.llm import build_chat_model

        llm = intake_llm or build_chat_model(lc)

    if a.controller=='agents':
        from rag.orchestration.agent_session import AgentDesignSession
        session=AgentDesignSession(spec,requirements=receipt,retriever=retriever,simulator=simulator,
            llm=agent_models,max_iterations=max_iter,root=a.output_dir,power_scope=a.power_scope,
            approve=(lambda params: input(f'Chạy geometry {params}? [y/N] ').strip().lower()=='y') if a.human_approval else None)
        state=session.advance(on_step=lambda node,data: print(f"Agent {data['role']}: {data['action']} — {data['justification']}",flush=True))
        print(state['report'])
        print(f'Đã lưu: {session.folder}')
        return

    session = DesignSession(spec, requirements=receipt, retriever=retriever, simulator=simulator, llm=llm,
                            max_iterations=max_iter, stop_on_pass=a.stop_on_pass, pause_before_simulation=a.human_approval,
                            optimizer=OptimizerConfig(a.optimizer, a.initial_points, a.seed), root=a.output_dir)

    def progress(node, data):
        if node == "propose":
            print(f"Proposal: {data.get('proposal', {})}", flush=True)
        elif node == "evaluate":
            trial = data["history"][0]
            print(f"Trial {trial['iteration']}: {trial['status']}, J={trial.get('objective')}", flush=True)

    state = session.advance(on_step=progress)
    while session.pending_simulation():
        print(json.dumps(state["candidate"], ensure_ascii=False, indent=2))
        if input(f"Chạy mô phỏng bằng '{simulator.name}'? [y/N] ").strip().lower() != "y":
            state = session.stop()
            break
        state = session.advance(on_step=progress)
    out = session.folder
    print(state.get("report") or f"Trạng thái: {state.get('status')} ({len(state.get('history', []))} lượt)")
    print(f"Đã lưu: {out}")
    if state.get("status") in {"optimizer_error", "simulator_error", "failed_constraints"}:
        raise SystemExit(1)


if __name__ == "__main__":
    raise SystemExit(main())
