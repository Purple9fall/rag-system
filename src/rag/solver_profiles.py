"""Select the local Mac, PC, or disabled solver connection."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from collections.abc import Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TARGET_FILE = PROJECT_ROOT / ".solver-target"
TARGETS = ("local", "pc", "off")


@dataclass(frozen=True)
class SolverProfile:
    target: str
    url: str | None
    token: str | None


def load_solver_profile(
    env: Mapping[str, str] | None = None,
    target_file: Path = TARGET_FILE,
) -> SolverProfile:
    values = os.environ if env is None else env
    target = values.get("EDA_SOLVER_TARGET", "").strip().lower()
    if not target:
        target = target_file.read_text().strip().lower() if target_file.exists() else "pc"
    if target not in TARGETS:
        raise ValueError("EDA_SOLVER_TARGET phải là local, pc hoặc off")
    if target == "off":
        return SolverProfile(target, None, None)
    if target == "local":
        url = values.get("EDA_LOCAL_SERVER_URL", "").strip() or "http://127.0.0.1:8002"
        token = values.get("EDA_LOCAL_API_TOKEN", "").strip() or None
    else:
        url = (values.get("EDA_PC_SERVER_URL") or values.get("EDA_SERVER_URL") or "").strip() or None
        # An explicitly empty PC token disables authentication for that profile.
        token = values.get("EDA_PC_API_TOKEN", values.get("EDA_API_TOKEN", "")).strip() or None
    return SolverProfile(target, url, token)


def select_solver_target(target: str, target_file: Path = TARGET_FILE) -> None:
    if target not in TARGETS:
        raise ValueError("Solver target phải là local, pc hoặc off")
    target_file.write_text(target + "\n", encoding="utf-8")
