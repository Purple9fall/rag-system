"""Public construction helpers usable from CLI or a notebook."""
from pathlib import Path

from .controller import Controller
from .persistence import RunStore
from .schemas import Limits, Requirements
from .tools.retrieval import RetrievalTool
from .tools.simulation import SimulationTool
from .validation import load_profile


def create_run(settings, request, *, root="data/processed/design_runs", platform_path=None,
               simulation_path="configs/design/simulation_profiles/mmi_2x2_2d.yaml",
               requirements=None, limits=None, plan_only=False):
    store, state = RunStore.create(root, request, profile=load_profile(platform_path),
                                  simulation_profile=load_profile(simulation_path), limits=limits or Limits())
    state.plan_only = plan_only
    if requirements is not None:
        state.requirements = Requirements.model_validate(requirements)
    store.save(state)
    return Controller(settings, store, state, RetrievalTool(settings), SimulationTool(settings), plan_only=plan_only)


def resume_run(settings, folder, *, plan_only=None):
    store = RunStore(folder)
    state = store.load()
    if plan_only is None:
        plan_only = state.plan_only or state.status == "planned"
    return Controller(settings, store, state, RetrievalTool(settings), SimulationTool(settings), plan_only=plan_only)

