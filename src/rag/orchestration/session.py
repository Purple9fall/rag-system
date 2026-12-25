"""Shared campaign runner for CLI and Chainlit; writes an audit snapshot at every node."""
from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

from rag.orchestration.design_graph import build_design_graph, initial_state, render_report, save_run
from rag.orchestration.eda.spec import DesignSpec

RAG = 'Hỏi đáp RAG'
KNOWLEDGE = 'Agent tri thức LangChain'
PLAN = 'MMI — chỉ đề xuất'
FULL = 'MMI — chạy đầy đủ'


class DesignSession:
    def __init__(self, spec: DesignSpec, *, retriever, simulator, llm=None, max_iterations=8, seed=0,
                 pause_before_simulation=False, root=None, optimizer=None, stop_on_pass=True, requirements=None):
        from langgraph.checkpoint.memory import InMemorySaver

        self.requirements=requirements
        if requirements is not None:
            import hashlib,json
            from dataclasses import asdict
            digest=hashlib.sha256(json.dumps(asdict(spec),sort_keys=True).encode()).hexdigest()
            if not requirements.get('confirmed') or requirements.get('spec_sha256')!=digest:
                raise ValueError('CTKT chưa được xác nhận hoặc spec đã thay đổi sau xác nhận')
        self.spec = spec
        self.simulator = simulator
        self.root = Path(root or os.getenv('DESIGN_RUNS_DIR', 'data/processed/design_runs'))
        self.graph = build_design_graph(retriever=retriever, simulator=simulator, llm=llm,
                                        max_iterations=max_iterations, seed=seed, optimizer=optimizer, stop_on_pass=stop_on_pass,
                                        human_approval=pause_before_simulation,
                                        checkpointer=InMemorySaver())
        self.config = {'configurable': {'thread_id': uuid4().hex}, 'recursion_limit': 4 * max_iterations + 12}
        self.started = False
        self.stopped = False
        self.folder = None

    def snapshot(self):
        return self.graph.get_state(self.config).values

    def pending_simulation(self):
        return not self.stopped and self.graph.get_state(self.config).next == ('simulate',)

    def advance(self, on_step=None):
        if self.stopped or (self.started and not self.pending_simulation()):
            raise ValueError('Phiên đã kết thúc hoặc đã dừng.')
        payload = None if self.started else initial_state(self.spec)
        if payload is not None and self.requirements is not None:payload['requirements']=self.requirements
        self.started = True
        audit = dict(self.snapshot()) if payload is None else dict(payload)
        for update in self.graph.stream(payload, self.config, stream_mode='updates'):
            for node, data in update.items():
                if node == '__interrupt__':
                    continue
                for key, value in data.items():
                    audit[key] = audit.get(key, []) + value if key in {'history', 'warnings'} else value
                saved = dict(audit)
                if node == 'check' and not audit.get('constraint_violations'):
                    saved['status'] = 'simulation_pending'
                elif node == 'simulate':
                    saved['status'] = 'awaiting_evaluation'
                self.folder = save_run(saved, self.root, folder=self.folder)
                if on_step:
                    on_step(node, data)
        state = dict(self.snapshot())
        if self.pending_simulation():
            state['status'] = 'awaiting_simulation'
        # Save an independent audit snapshot on every interruption or completion.
        state['report'] = state.get('report') or render_report(state, self.simulator.name)
        self.folder = save_run(state, self.root, folder=self.folder)
        if not self.pending_simulation():
            try:
                from .plots import plot_campaign
                plot_campaign(state,self.folder)
                if (self.folder/'convergence.png').exists():
                    state['report'] += '\n## Biểu đồ\n\n![BO convergence](convergence.png)\n\n![Best spectra](best_spectra.png)\n'
                    save_run(state,self.root,folder=self.folder)
            except ImportError:
                pass
            from .plots import attach_solver_figures
            state['report'] += attach_solver_figures(state,self.folder)
            save_run(state,self.root,folder=self.folder)
        return state

    def stop(self):
        self.stopped = True
        state = dict(self.snapshot())
        state['status'] = 'aborted'
        state['report'] = render_report(state, self.simulator.name)
        self.folder = save_run(state, self.root, folder=self.folder)
        return state
