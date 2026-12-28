"""Bounded multi-agent campaign. Solvers and BO are explicitly selected tools."""
from dataclasses import asdict
import json
from pathlib import Path
from uuid import uuid4
from .design_agents import AgentTeam
from .design_contract import DesignContract
from .design_verification import plan, assess, measured_metrics
from .eda.constraints import check_candidate, FabConstraints
from .eda.spec import evaluate_spec
from .eda.optimizer import propose, OptimizerConfig

class AgentDesignSession:
    def __init__(self, spec, *, requirements, llm, retriever, simulator, max_iterations=10,
                 root='data/processed/design_runs', power_scope='modal', approve=None):
        self.spec=spec
        if requirements and 'confirmed_spec' in requirements:
            import hashlib
            digest=hashlib.sha256(json.dumps(asdict(spec),sort_keys=True).encode()).hexdigest()
            if not requirements.get('confirmed') or requirements.get('spec_sha256')!=digest:
                raise ValueError('CTKT not confirmed or changed after confirmation')
        self.contract=DesignContract.from_spec(spec,requirements)
        self.team=AgentTeam(llm)
        self.retriever,self.simulator=retriever,simulator
        if not isinstance(max_iterations,int) or isinstance(max_iterations,bool) or max_iterations < 1:
            raise ValueError('Solver budget must be a positive integer')
        if power_scope not in ('modal','flux'):
            raise ValueError('power_scope must be modal or flux')
        self.budget=max_iterations
        self.power_scope=power_scope
        self.approve=approve
        self.folder=Path(root)/('agents_'+uuid4().hex[:12])
        self.state={'status':'running','contract':self.contract.model_dump(),'history':[],
                    'requirements':requirements,'evidence':[],'messages':[],'verification':[],'solver_calls':0}

    def pending_simulation(self):
        return False  # agents UI explicitly approves the bounded campaign as a whole

    def stop(self):
        self.state['status']='aborted'
        self.save()
        return self.state

    def save(self):
        self.folder.mkdir(parents=True,exist_ok=True)
        s=self.state
        s['agent_events']=self.team.events
        s['token_usage']={role:{**getattr(model,'usage',{}),'estimated_usd':model.cost() if hasattr(model,'cost') else None} for role,model in self.team.models.items()}
        temp=self.folder/'history.json.tmp'
        temp.write_text(json.dumps(s,ensure_ascii=False,indent=2,default=str))
        temp.replace(self.folder/'history.json')
        lines=['# Agent-led MMI campaign','',f"Status: {s['status']}",
               f"Solver calls: {s['solver_calls']}/{self.budget}",
               'Requirements, assumptions and initial geometry: history.json',
               'A passing exploration score is not physical verification.','',
               '| Trial | Result | J |','|---|---|---|']
        lines += [f"| {i} | {h['result']['status']} | {h.get('evaluation',{}).get('objective','—')} |" for i,h in enumerate(s['history'])]
        lines += ['','## Verification',json.dumps(s['verification'],ensure_ascii=False,indent=2)]
        (self.folder/'report.md').write_text('\n'.join(lines))

    def run_solver(self,params,verification=False):
        params=self.contract.validate_candidate(params,verification=verification)
        if not verification and any(h['params']==params for h in self.state['history']):
            raise ValueError('Duplicate geometry already attempted in this campaign')
        violations=check_candidate(params,FabConstraints())
        if violations: raise ValueError('; '.join(violations))
        if self.state['solver_calls']>=self.budget: raise ValueError('Solver budget exhausted')
        if self.approve and not self.approve(params): raise InterruptedError('User cancelled')
        self.state['solver_calls']+=1
        self.save() # record reservation before sending job
        try:
            result=self.simulator.simulate(params)
        except Exception as exc:
            from .errors import redact
            # Submission may have succeeded before the response was lost. Never resubmit.
            result={'status':'failed','metrics':None,'error':redact(exc),'meta':{'stop_retry':True}}
        if (result.get('meta') or {}).get('stop_retry'):
            self.state['status']='solver_state_unknown'
        return params,result

    def observe(self,params,hypothesis=None):
        params,result=self.run_solver(params)
        row={'params':params,'result':result,'hypothesis':hypothesis}
        if result['status']=='ok':
            try:
                metrics=measured_metrics(result,self.spec,self.power_scope)
                row['evaluation']=evaluate_spec(metrics,self.spec)
                row['metrics']=metrics
                if hypothesis and 'expected_metric' in hypothesis:
                    key=hypothesis['expected_metric']
                    value=metrics.get(key+'_worst',metrics.get(key))
                    if value is not None:
                        threshold=hypothesis['success_threshold']
                        direction=hypothesis['expected_direction']
                        if direction in ('at_most','at_least'):
                            row['hypothesis_test']={'value':value,'threshold':threshold,
                                'supported':value<=threshold if direction=='at_most' else value>=threshold}
                        elif self.state['history']:
                            previous=self.state['history'][-1].get('metrics',{})
                            baseline=previous.get(key+'_worst',previous.get(key))
                            if baseline is not None:
                                row['hypothesis_test']={'value':value,'baseline':baseline,
                                    'supported':value<baseline if direction=='decrease' else value>baseline}
            except Exception as exc:
                from .errors import redact
                row['measurement_error']=redact(exc)
        self.state['history'].append(row)
        self.save()

    def context(self):
        return {'contract':{'requirements':self.contract.requirements,'materials':self.contract.materials,
                           'initial_geometry':self.contract.initial_geometry,'locked_geometry':self.contract.locked_geometry,
                           'bounds':self.contract.bounds},
                'budget_remaining':self.budget-self.state['solver_calls'],
                'evidence':self.state['evidence'],'messages':self.state['messages'][-8:],
                'history':[{'trial_id':i,'params':h['params'],'evaluation':h.get('evaluation'),
                            'hypothesis':h.get('hypothesis'),'metrics':h.get('metrics'),
                            'result_status':h['result'].get('status'), 'measurement_error':h.get('measurement_error')} for i,h in enumerate(self.state['history'])],
                'verification':self.state['verification'],
                'power_scope':self.power_scope}

    def advance(self,on_step=None):
        role='requirements'
        for _ in range(max(12,self.budget*5)):
            if self.state['status']!='running':break
            try:
                action=self.team.decide(role,self.context())
                self.state['messages'].append({'role':role,**action.model_dump()})
                if on_step:on_step('agent',{'role':role,**action.model_dump()})
                if action.action=='research':
                    docs=self.retriever.invoke(action.query)
                    for doc in docs[:5]:
                        self.state['evidence'].append({'ref':f"E{len(self.state['evidence'])+1}",
                            'text':doc.page_content[:2000],'metadata':doc.metadata})
                    role='research' if role!='research' else 'design'
                elif action.action=='propose':
                    self.observe(action.params,action.hypothesis.model_dump())
                    role='review'
                elif action.action=='optimize':
                    # BO is a bounded local tool. Width and other parameters remain at the chosen seed.
                    start=self.contract.initial_candidate()
                    if self.state['history']:start=self.state['history'][-1]['params']
                    bounds=action.bounds
                    if not {"mmi_width_um","mmi_length_um"}.issubset(bounds):
                        raise ValueError("BO tool requires W/L bounds; locked variables may have equal bounds")
                    if not set(bounds).issubset(self.contract.bounds):raise ValueError("Unknown BO variable")
                    for k,(lo,hi) in bounds.items():
                        allowed=self.contract.bounds[k]
                        if not allowed[0]<=lo<=hi<=allowed[1]:raise ValueError('BO bounds outside contract')
                    history=[{"params":h["params"], "status":h["result"]["status"],
                              "objective":h.get("evaluation",{}).get("objective")} for h in self.state["history"]]
                    for i in range(min(action.steps,self.budget-self.state['solver_calls'])):
                        params,meta=propose(history,start,bounds,len(history),OptimizerConfig(initial_points=2))
                        self.observe(params,{'tool':'BO','proposal':meta})
                        h=self.state['history'][-1]
                        history.append({'params':params,'status':h['result']['status'],
                                        'objective':h.get('evaluation',{}).get('objective')})
                        if self.state['status']!='running':break
                    role='review'
                elif action.action=='verify':
                    if action.trial_id is None or not 0<=action.trial_id<len(self.state['history']):raise ValueError('Unknown trial')
                    schedule=plan(self.state['history'][action.trial_id]['params'],extended=True)
                    if self.budget-self.state['solver_calls']<len(schedule):raise ValueError('Reserve five solver calls for verification')
                    records=[]
                    for item in schedule:
                        params,result=self.run_solver(item['params'],verification=True)
                        records.append({'name':item['name'],'params':params,'result':result})
                        self.state['verification_pending']=records
                        self.save()
                        if self.state['status']!='running':break
                    verdict=assess(records,self.spec,power_scope=self.power_scope)
                    self.state['verification'].append({'trial_id':action.trial_id,'records':records,**verdict})
                    if verdict['verified'] and self.state['status']=='running':self.state['status']='verified'
                    role='design'
                elif role in ('requirements','research'):role='design'
                elif role=='review':role='design'
                else:self.state['status']='finished_unverified'
            except InterruptedError:
                self.state['status']='aborted'
            except Exception as exc:
                from .errors import redact
                self.state['messages'].append({'role':role,'tool_error':redact(exc)})
                role='design'
            self.save()
            if self.state['solver_calls']>=self.budget and self.state['status']=='running':
                self.state['status']='budget_exhausted_unverified'
        if self.state['status']=='running':self.state['status']='decision_budget_exhausted'
        self.save()
        from .plots import attach_solver_figures
        artifacts={'history':[{'iteration':i,'params':h['params'],'meta':h['result'].get('meta',{})} for i,h in enumerate(self.state['history'])]}
        gallery=attach_solver_figures(artifacts,self.folder)
        with (self.folder/'report.md').open('a') as f:f.write(gallery)
        self.state['report']=(self.folder/'report.md').read_text()
        return self.state
