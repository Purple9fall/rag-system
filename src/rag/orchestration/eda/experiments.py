"""Reproducible DOE, held-out surrogate and fabrication-corner experiments.

Every physical row uses the normal simulator adapter and contract validation.
Thickness/etch variations require an explicit case model, never an invented index.
"""
from itertools import product
import json,time,hashlib
from pathlib import Path
import numpy as np
from .spec import evaluate_spec
from ..design_verification import measured_metrics


def sweep(contract, axes, simulator, spec, folder, *, budget, power_scope='modal'):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if not axes or any(not values for values in axes.values()):raise ValueError('Empty DOE axes')
    points=list(product(*axes.values()))
    if len(points)>budget:raise ValueError('DOE exceeds solver budget')
    dataset=folder/"dataset.jsonl"
    prior=sum(1 for _ in dataset.open()) if dataset.exists() else 0
    rows=[]
    for values in points:
        params={**contract.initial_candidate(),**dict(zip(axes,values))}
        row={'id':prior+len(rows),'params':params,'scope':power_scope,'backend':simulator.name}
        start=time.monotonic()
        try:
            params=contract.validate_candidate(params)
            result=simulator.simulate(params);row['result']=result
            if result.get('status')=='ok':
                metrics=measured_metrics(result,spec,power_scope)
                row.update(metrics=metrics,evaluation=evaluate_spec(metrics,spec))
        except Exception as exc:row['error']=type(exc).__name__+': '+str(exc)
        row['seconds']=time.monotonic()-start
        rows.append(row)
        with (folder/'dataset.jsonl').open('a') as f:f.write(json.dumps(row,default=str)+'\n')
        if (row.get('result',{}).get('meta') or {}).get('stop_retry'):break
    import csv
    csv_path=folder/'metrics.csv'
    new=not csv_path.exists()
    with csv_path.open('a') as f:
        writer=csv.writer(f)
        if new:writer.writerow(['id',*axes,'status','J','seconds'])
        for r in rows:writer.writerow([r['id'],*[r['params'][k] for k in axes],r.get('result',{}).get('status','invalid'),r.get('evaluation',{}).get('objective'),r['seconds']])
    return rows


def train_surrogate(rows, *, features=('mmi_width_um','mmi_length_um'), target='excess_loss_db_worst',seed=0):
    good=[r for r in rows if r.get('result',{}).get('status')=='ok' and target in r.get('metrics',{})]
    if len(good)<12:raise ValueError('Need >=12 successful observations for train/hold-out baseline')
    # Do not mix model fidelity, materials, interfaces or power definitions.
    signatures={json.dumps({k:v for k,v in r['params'].items() if k not in features},sort_keys=True)+r['scope']+r['backend'] for r in good}
    if len(signatures)!=1:raise ValueError('Incompatible model/measurement conditions')
    unique={tuple(r['params'][k] for k in features):r for r in good}
    if len(unique)!=len(good):raise ValueError('Duplicate geometry would leak across split')
    x=np.array([[r['params'][k] for k in features] for r in good],float)
    y=np.array([r['metrics'][target] for r in good],float)
    if not np.isfinite(x).all() or not np.isfinite(y).all():raise ValueError('Nonfinite training data')
    ids=np.random.default_rng(seed).permutation(len(y));n=max(3,len(y)//5)
    test,train=ids[:n],ids[n:]
    mean=x[train].mean(0);scale=x[train].std(0)
    if np.any(scale==0):raise ValueError('Feature has no training variation')
    def design(a):
        z=(a-mean)/scale
        return np.column_stack([np.ones(len(z)),z,z*z,*[z[:,i]*z[:,j] for i in range(z.shape[1]) for j in range(i)]])
    start=time.perf_counter();a=design(x[train]);coef=np.linalg.solve(a.T@a+1e-8*np.eye(a.shape[1]),a.T@y[train])
    fit_s=time.perf_counter()-start
    start=time.perf_counter();pred=design(x[test])@coef;predict_s=time.perf_counter()-start
    error=pred-y[test];den=float(sum((y[test]-y[test].mean())**2))
    return {'model':'quadratic_ridge_baseline','features':list(features),'target':target,'seed':seed,
            'coefficients':coef.tolist(),'mean':mean.tolist(),'scale':scale.tolist(),
            'train_ids':[good[i]['id'] for i in train],'test_ids':[good[i]['id'] for i in test],
            'MAE':float(np.mean(abs(error))),'RMSE':float(np.sqrt(np.mean(error**2))),
            'R2':None if den==0 else 1-float(sum(error**2))/den,
            'fit_seconds':fit_s,'predict_seconds':predict_s,'test_samples':len(test),
            'mean_solver_seconds':float(np.mean([r['seconds'] for r in good])),
            'note':'Timing measures this dataset only; no claim about physics accuracy outside sampled domain'}


def tolerance_cases(nominal, variations):
    """Explicit geometric process offsets. No unsupported thickness surrogate."""
    allowed={'mmi_width_um','mmi_length_um','input_offset_um','output_offset_um','wg_width_nm'}
    if not 2<=len(variations)<=3:raise ValueError('Specify 2–3 process variables with explicit offsets')
    if not set(variations)<=allowed:raise ValueError('Thickness/etch needs an explicit stack-aware solver and calibration per case')
    for offsets in variations.values():
        if not offsets or not all(np.isfinite(v) for v in offsets):raise ValueError('Invalid process offsets')
    return [{**nominal,**{k:nominal[k]+delta for k,delta in zip(variations,values)}} for values in product(*variations.values())]


def robust_summary(rows):
    valid=[r for r in rows if 'evaluation' in r]
    return {'cases':len(rows),'evaluated':len(valid),'all_cases_evaluated':len(valid)==len(rows),
            'worst_J':max((r['evaluation']['objective'] for r in valid),default=None),
            'sampled_pass_fraction':sum(r['evaluation']['passed'] for r in valid)/len(rows) if rows else None,
            'note':'Deterministic corner pass fraction, not statistical fabrication yield'}


def compare_candidates(groups):
    """Rank explicit nominal/corner evaluations; failed corners cannot win."""
    summaries={name:robust_summary(rows) for name,rows in groups.items()}
    eligible=[name for name,s in summaries.items() if s['cases'] and s['all_cases_evaluated']]
    winner=min(eligible,key=lambda name:summaries[name]['worst_J']) if eligible else None
    return {'candidates':summaries,'robust_candidate':winner,
            'scope':'Best worst-case J among supplied candidates and corners; not global robust optimum'}


def benchmark_runs(groups):
    """Compare recorded solver costs under identical model and metric conditions."""
    signatures=set();reports={}
    for name,rows in groups.items():
        for r in rows:
            params=r['params']
            signatures.add(json.dumps({k:v for k,v in params.items() if k not in ('mmi_width_um','mmi_length_um','input_offset_um','output_offset_um')},sort_keys=True)+r['scope']+r['backend'])
        ok=[r for r in rows if r.get('evaluation')]
        reports[name]={'attempted':len(rows),'valid':len(ok),'solver_seconds':sum(r['seconds'] for r in rows),
            'best_J':min((r['evaluation']['objective'] for r in ok),default=None),
            'feasible':sum(r['evaluation']['passed'] for r in ok)}
    if len(signatures)!=1:raise ValueError('Benchmark uses different stacks/fidelity/power scopes')
    if len({v['attempted'] for v in reports.values()})!=1:raise ValueError('Benchmark budgets differ')
    return {'runs':reports,'note':'Observed comparison only; no universal speedup claim'}
