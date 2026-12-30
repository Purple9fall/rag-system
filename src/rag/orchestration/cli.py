"""Unified design CLI: plan, probe, intake, or run the Supervisor campaign."""
from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path
from uuid import uuid4

from .eda.sin_baseline import SiNBaselineContract, SiNMMI3DSimulator
from .supervisor import SupervisorBudget, SupervisorSession, RoleMeter, CampaignStopped, public_text

ROOT=Path(__file__).resolve().parents[3]


def probe_supervisor(session):
    """Two native tool-call turns, read-only. Never invokes workers/RAG/solver."""
    from langchain.agents import create_agent
    from langchain.agents.middleware import ModelCallLimitMiddleware
    from langchain.tools import tool
    called=[]
    @tool
    def supervisor_connection_test() -> dict:
        """Read-only connection test. Return OK without calling any solver or worker."""
        called.append(True)
        return {'status':'OK','solver_calls':0,'side_effects':False}
    agent=create_agent(session.models['supervisor'].model,[supervisor_connection_test],
                       system_prompt='Call supervisor_connection_test exactly once, then reply OK. Do not expose reasoning.',
                       middleware=[RoleMeter(session,'supervisor'),ModelCallLimitMiddleware(run_limit=4,exit_behavior='error')])
    try:
        result=agent.invoke({'messages':[{'role':'user','content':'Test the supervisor native tool-call round trip.'}]},
                            config={'recursion_limit':20,'max_concurrency':1})
        session.state.update(status='probe_passed' if called else 'probe_no_tool_call',
                             summary=public_text(result['messages'][-1].content),probe_tool_calls=len(called))
    except Exception as exc:
        from .errors import redact
        session.state.update(status='probe_failed',orchestration_error=redact(exc))
    session.save();session.write_report()
    return session.state


def main(argv=None):
    parser=argparse.ArgumentParser(prog="lc_design.py", description=__doc__)
    parser.add_argument('--mode',choices=['plan','probe','intake','run'],default=None)
    parser.add_argument('--profile',type=Path,default=ROOT.parent/'lumerical-automation/configs/sin350_baseline.json')
    source=parser.add_mutually_exclusive_group()
    source.add_argument('--request')
    source.add_argument('--request-file',type=Path)
    source.add_argument('--use-profile-targets',action='store_true')
    parser.add_argument('--solver-budget','--max-iter',dest='solver_budget',type=int,default=10)
    parser.add_argument('--llm-budget',type=int,default=80)
    parser.add_argument('--supervisor-calls',type=int,default=30)
    parser.add_argument('--worker-calls',type=int,default=8)
    parser.add_argument('--batch-size',type=int,default=6)
    parser.add_argument('--verification-reserve',type=int)
    parser.add_argument('--token-budget',type=int,default=200000)
    parser.add_argument('--solver-timeout',type=int,default=21600)
    parser.add_argument('--wall-timeout',type=float,default=86400.)
    parser.add_argument('--seed',type=int,default=0)
    parser.add_argument('--no-retrieval',action='store_true')
    parser.add_argument('--human-in-the-loop','--human-approval',dest='human_in_the_loop',action='store_true',help='Pause before delegating and before EVERY solver submission')
    parser.add_argument('--log-json',action='store_true',help='Print structured events instead of readable terminal lines')
    parser.add_argument('--output',type=Path,help='Optional; defaults to a new timestamped folder under data/processed/design_runs')
    # Accepted only for commands copied from older runbooks; no alternate controller.
    parser.add_argument('--controller',choices=['supervisor'],help=argparse.SUPPRESS)
    parser.add_argument('--backend',choices=['meep-sin3d'],help=argparse.SUPPRESS)
    args=parser.parse_args(argv)
    if args.mode is None:
        args.mode='run' if args.request is not None or args.request_file is not None or args.use_profile_targets else 'plan'
    try:
        contract=SiNBaselineContract.load(args.profile)
        request=args.request_file.read_text(encoding='utf-8') if args.request_file else (args.request or '')
        if args.mode in ('run','intake') and not request.strip() and not args.use_profile_targets:
            raise ValueError('Run needs --request, --request-file or --use-profile-targets')
        if not 5<=args.solver_timeout<=86400:raise ValueError('solver-timeout must be 5..86400')
        reserve=args.verification_reserve if args.verification_reserve is not None else (5 if args.solver_budget>=6 else 0)
        budget=SupervisorBudget(solver_calls=args.solver_budget,model_calls=args.llm_budget,
                                supervisor_calls=args.supervisor_calls,worker_calls=args.worker_calls,
                                batch_solver_calls=args.batch_size,verification_reserve=reserve,
                                reported_tokens=args.token_budget,wall_seconds=args.wall_timeout)
        folder=(args.output if args.output is not None else
                ROOT/'data/processed/design_runs'/f"supervisor_{args.mode}_{datetime.now():%Y%m%d-%H%M%S}_{uuid4().hex[:8]}").expanduser().resolve()
        if folder.exists():raise ValueError('Choose a new output folder; existing campaigns are preserved')
        if args.mode=='plan':
            folder.mkdir(parents=True)
            manifest={'status':'planned','mode':'supervisor','profile':contract.profile,'profile_file_sha256':contract.sha256,
                      'request':request,'budgets':vars(budget),'workflow':'meep_sin_mmi_3d',
                      'tools':['requirements_agent','research_agent','design_agent','review_agent','campaign_status','finish_campaign'],
                      'llm_calls':0,'solver_calls':0,'ready_for_signoff':False,
                      'initial_resource_estimate':contract.resource_estimate(contract.candidate(contract.profile['design_space']['initial']))}
            (folder/'plan.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
            print('Plan only: no model/RAG/solver requests.')
            print('Supervisor: DeepSeek; workers are tools; Design may run a bounded multi-experiment task.')
            print('Budgets:',vars(budget));print('Plan:',folder/'plan.json')
            return 0
        from .config import load_lc_settings
        from .llm import build_supervised_models
        from rag.config import load_settings
        settings=load_lc_settings()
        models=build_supervised_models(settings)
        eda=replace(load_settings(),eda_job_wait_timeout=float(args.solver_timeout))
        factory=None
        if not args.no_retrieval:
            from .grounded_proposals import build_retriever
            factory=build_retriever
        def progress(event):
            if args.log_json:
                print(json.dumps(event,ensure_ascii=False),flush=True)
            else:
                detail={k:v for k,v in event.items() if k not in ('kind','seconds')}
                print(f"[{event['seconds']:8.1f}s] {event['kind']} | {json.dumps(detail,ensure_ascii=False)}",flush=True)
        def human(stage,data):
            print('\n[HUMAN CHECKPOINT]',stage,json.dumps(data,ensure_ascii=False),flush=True)
            while True:
                command=input('Enter/c: tiếp tục | status: xem trạng thái | stop: dừng campaign > ').strip().lower()
                if command in ('','c','continue','tiếp tục'):return True
                if command in ('stop','q','quit','dừng','hủy','huỷ'):return False
                if command=='status':print(json.dumps(session.status(),ensure_ascii=False,indent=2))
                else:print('Đang tạm dừng. Nhập c để tiếp tục hoặc stop để dừng.')
        session=SupervisorSession(contract,models=models,simulator=SiNMMI3DSimulator(eda),folder=folder,
                                  request=request,use_profile_targets=args.use_profile_targets or args.mode=='probe',
                                  retriever_factory=factory,budget=budget,seed=args.seed,on_event=progress,
                                  human_checkpoint=human if args.human_in_the_loop else None)
        if args.mode=='intake':
            session.delegate('requirements','Normalize the supplied CTKT only; do not call solver.')
            if session.state['requirements_ready']:
                session.state['status']='intake_passed'
                session.state['summary']='CTKT đã chuẩn hóa thành công. Đây là kiểm tra Requirements riêng; không gọi Supervisor hoặc solver.'
            session.save();session.write_report();state=session.state
        else:
            state=probe_supervisor(session) if args.mode=='probe' else session.run()
        print('Status:',state['status']);print('Solver jobs:',state['solver_calls'])
        print('Provider token usage:',json.dumps(state['token_usage'],ensure_ascii=False))
        print('Report:',folder/'report.md')
        return 0 if state['status'] in ('intake_passed','probe_passed','finished_unverified','nominal_feasible_unverified') else 1
    except (ValueError,OSError,KeyError) as exc:
        from .errors import redact
        parser.error(redact(exc))


if __name__=='__main__':raise SystemExit(main())
