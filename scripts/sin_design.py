"""Plan/evaluate/BO for the explicitly assumed full-stack SiN350 baseline; W/L only."""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from rag.orchestration.eda.sin_baseline import SiNBaselineContract, SiNMMI3DSimulator
from rag.orchestration.eda.spec import evaluate_spec


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile",type=Path,default=ROOT.parent/"lumerical-automation/configs/sin350_baseline.json")
    parser.add_argument("--mode",choices=["plan","evaluate","bayes"],default="plan")
    parser.add_argument("--max-iter",type=int,default=1)
    parser.add_argument("--initial-points",type=int,default=4)
    parser.add_argument("--seed",type=int,default=0)
    parser.add_argument("--solver-timeout",type=int,default=21600,
                        help="Per-job wait/worker timeout in seconds; not an estimated runtime")
    parser.add_argument("--width-um",type=float)
    parser.add_argument("--length-um",type=float)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    try:
        if not 1<=args.max_iter<=1000:raise ValueError("max-iter must be between 1 and 1000")
        if args.initial_points<2:raise ValueError("initial-points must be >=2")
        if not 5<=args.solver_timeout<=86400:raise ValueError("solver-timeout must be 5..86400 seconds")
        if args.mode!="bayes" and args.max_iter!=1:raise ValueError("Use mode bayes for multiple iterations")
        contract=SiNBaselineContract.load(args.profile)
        start=dict(contract.profile["design_space"]["initial"])
        for key,value in (("mmi_width_um",args.width_um),("mmi_length_um",args.length_um)):
            if value is not None:start[key]=value
        candidate=contract.candidate(start)
        folder=args.output.expanduser().resolve()
        if folder.exists():raise ValueError("Choose a new output directory")
        folder.mkdir(parents=True)
        manifest={"profile":contract.profile,"profile_sha256":contract.sha256,"mode":args.mode,
                  "start":start,"bounds":contract.bounds,"solver_call_budget":args.max_iter,
                  "solver_timeout_seconds":args.solver_timeout,
                  "solver_calls":0,"initial_resource_estimate":contract.resource_estimate(candidate),
                  "llm_calls":0,"ready_for_signoff":False,"history":[],
                  "status":"planned" if args.mode=="plan" else "running"}
        def save():
            temp=folder/"history.json.tmp"
            temp.write_text(json.dumps(manifest,indent=2,ensure_ascii=False))
            temp.replace(folder/"history.json")
        save()
        if args.mode=="plan":
            print("Plan only: no LLM or solver job submitted.")
            print("Free variables:",contract.bounds)
            print("Initial candidate:",start)
            print("Initial resource estimate:",manifest["initial_resource_estimate"])
            print("Review assumptions and fixed parameters:",folder/"history.json")
            return 0
        from rag.config import load_settings
        simulator=SiNMMI3DSimulator(replace(load_settings(),eda_job_wait_timeout=float(args.solver_timeout)))
        observations=[]
        for iteration in range(args.max_iter):
            if args.mode=="bayes":
                from rag.orchestration.eda.optimizer import propose, OptimizerConfig
                variables,proposal=propose(observations,start,contract.bounds,iteration,
                                            OptimizerConfig(initial_points=args.initial_points,seed=args.seed))
            else:variables,proposal=start,{"phase":"single_evaluation"}
            params=contract.candidate(variables)
            row={"iteration":iteration,"params":params,"proposal":proposal,"status":"submitted"}
            row["resource_estimate"]=contract.resource_estimate(params)
            if not row["resource_estimate"]["within_grid_limit"]:
                row.update(status="resource_rejected",error="Grid exceeds profile limit; no solver job submitted")
                manifest["history"].append(row)
                observations.append({"params":variables,"status":"rejected","objective":None})
                save();continue
            manifest["solver_calls"]+=1
            manifest["history"].append(row);save() # record before submitting: no automatic retry
            print(f"[{iteration+1}/{args.max_iter}] W={variables['mmi_width_um']:.4f}, L={variables['mmi_length_um']:.4f}",flush=True)
            result=simulator.simulate(params)
            row.update(result=result,status=result["status"])
            if result["status"]=="ok":
                try:row["evaluation"]=evaluate_spec(result["metrics"],contract.evaluation_spec())
                except (ValueError,KeyError) as exc:
                    row.update(status="invalid_measurement",measurement_error=str(exc))
            observations.append({"params":variables,"status":row["status"],"objective":row.get("evaluation",{}).get("objective")})
            save()
            if result.get("meta",{}).get("stop_retry"):
                manifest["status"]="solver_state_unknown";break
            if row.get("evaluation",{}).get("passed"):
                manifest["status"]="nominal_feasible_unverified";break
        else:manifest["status"]="budget_exhausted"
        successful=[r for r in manifest["history"] if "evaluation" in r]
        manifest["best_observed_iteration"]=(min(successful,key=lambda r:r["evaluation"]["objective"])["iteration"] if successful else None)
        save();print("Status:",manifest["status"]);print("History:",folder/"history.json")
        return 0 if successful else 1
    except (ValueError,KeyError,OSError) as error:parser.error(str(error))


if __name__=="__main__":raise SystemExit(main())
