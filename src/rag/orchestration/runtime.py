"""Lắp các thành phần thật của repo (cần PostgreSQL, Qdrant, .env). Chưa có test tự động."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .config import LCSettings, load_lc_settings
from .eda.simulators import MeepMMI2x2Simulator, SyntheticMMISimulator


@dataclass
class Runtime:
    lc: LCSettings
    rag_settings: Any
    funnel: Any
    toolbox: Any


def build_runtime() -> Runtime:
    from rag.config import load_settings
    from rag.factory import build_funnel
    from .toolbox import KnowledgeToolBox

    rag_settings = load_settings()
    funnel = build_funnel(rag_settings)
    toolbox = KnowledgeToolBox(funnel)
    return Runtime(load_lc_settings(), rag_settings, funnel, toolbox)


def build_simulator(lc: LCSettings, rag_settings: Any = None):
    if lc.eda_backend == "meep":
        return MeepMMI2x2Simulator(settings=rag_settings)
    return SyntheticMMISimulator()
