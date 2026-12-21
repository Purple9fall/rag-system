"""Session adapter for the LangGraph design workflow used by Chainlit."""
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
                 pause_before_simulation=False, root=None):
        from langgraph.checkpoint.memory import InMemorySaver

        self.spec = spec
        self.simulator = simulator
        self.root = Path(root or os.getenv('DESIGN_RUNS_DIR', 'data/processed/design_runs'))
        self.graph = build_design_graph(retriever=retriever, simulator=simulator, llm=llm,
                                        max_iterations=max_iterations, seed=seed,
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
        self.started = True
        for update in self.graph.stream(payload, self.config, stream_mode='updates'):
            if on_step:
                for node, data in update.items():
                    if node != '__interrupt__':
                        on_step(node, data)
        state = dict(self.snapshot())
        if self.pending_simulation():
            state['status'] = 'awaiting_simulation'
        # Save an independent audit snapshot on every interruption or completion.
        state['report'] = state.get('report') or render_report(state, self.simulator.name)
        self.folder = save_run(state, self.root, folder=self.folder)
        return state

    def stop(self):
        self.stopped = True
        state = dict(self.snapshot())
        state['status'] = 'aborted'
        state['report'] = render_report(state, self.simulator.name)
        self.folder = save_run(state, self.root, folder=self.folder)
        return state
