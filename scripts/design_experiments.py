"""Run a versioned DOE or train a surrogate from existing observations."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rag.orchestration.eda.experiments import sweep,train_surrogate,tolerance_cases,robust_summary,compare_candidates,benchmark_runs
from rag.orchestration.eda.spec import DesignSpec
from rag.orchestration.design_contract import DesignContract
from rag.orchestration.eda.simulators import SyntheticMMISimulator,MeepMMI2x2Simulator

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('mode',choices=['sweep','surrogate','tolerance','compare','benchmark','bo','random'])
p.add_argument('--config',required=True,help='Explicit spec, geometry axes or process offsets, backend and budget JSON')
p.add_argument('--output',required=True)
a=p.parse_args();cfg=json.loads(Path(a.config).read_text());out=Path(a.output)
if out.exists():p.error('Use a new output directory')
out.mkdir(parents=True)
(out/'config.json').write_text(json.dumps(cfg,indent=2))
if a.mode in ('compare','benchmark'):
 groups={name:[json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()] for name,path in cfg['datasets'].items()}
 report=compare_candidates(groups) if a.mode=='compare' else benchmark_runs(groups)
 (out/'comparison.json').write_text(json.dumps(report,indent=2))
elif a.mode=='surrogate':
 rows=[json.loads(x) for x in Path(cfg['dataset']).read_text().splitlines() if x.strip()]
 model=train_surrogate(rows,features=tuple(cfg.get('features',['mmi_width_um','mmi_length_um'])),target=cfg.get('target','excess_loss_db_worst'),seed=cfg.get('seed',0))
 (out/'surrogate.json').write_text(json.dumps(model,indent=2))
else:
 spec=DesignSpec(**cfg['spec']);contract=DesignContract.from_spec(spec,{})
 backend=cfg['backend']
 if backend not in ('synthetic','meep'):p.error('Unknown backend')
 if backend=='meep':
  from rag.config import load_settings
  simulator=MeepMMI2x2Simulator(load_settings())
 else:simulator=SyntheticMMISimulator()
 if a.mode in ('bo','random'):
  from rag.orchestration.eda.optimizer import propose,OptimizerConfig
  bounds=cfg['bounds'];start=contract.initial_candidate();history=[];rows=[]
  for i in range(cfg['budget']):
   params,proposal=propose(history,start,bounds,i,OptimizerConfig(method='bayes' if a.mode=='bo' else 'random',initial_points=cfg.get('initial_points',4),seed=cfg.get('seed',0)))
   batch=sweep(contract,{k:[params[k]] for k in bounds},simulator,spec,out,budget=1,power_scope=cfg.get('power_scope','modal'))
   row=batch[0];rows+=batch
   history.append({'params':row['params'],'status':row.get('result',{}).get('status','invalid'),'objective':row.get('evaluation',{}).get('objective')})
   if (row.get('result',{}).get('meta') or {}).get('stop_retry'):break
 elif a.mode=='sweep':rows=sweep(contract,cfg['axes'],simulator,spec,out,budget=cfg['budget'],power_scope=cfg.get('power_scope','modal'))
 else:
  # Run a singleton DOE per explicit corner; each validated and logged, shared budget.
  cases=tolerance_cases(contract.initial_candidate(),cfg['variations'])
  if len(cases)>cfg['budget']:p.error('Tolerance cases exceed budget')
  rows=[]
  for case in cases:
   axes={k:[case[k]] for k in cfg['variations']}
   rows+=sweep(contract,axes,simulator,spec,out,budget=1,power_scope=cfg.get('power_scope','modal'))
   if (rows[-1].get('result',{}).get('meta') or {}).get('stop_retry'):break
 (out/'summary.json').write_text(json.dumps(robust_summary(rows),indent=2))
print(out)
