"""Deterministic gate between generated designs and the PC workflow."""
from __future__ import annotations

import math
from pathlib import Path

import yaml

from .schemas import Candidate, MMIParameters, RunState


def load_profile(path: str | Path | None) -> dict:
    if path is None:
        return {}
    value = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("parameters"), dict):
        raise ValueError("Profile must contain a parameters mapping")
    # Restrict profiles to data; credentials and executable code have no role here.
    return value


def validate_candidate(state: RunState, candidate: Candidate) -> dict:
    req = state.requirements
    if req is None:
        raise ValueError("Requirements must be recorded first")
    missing = req.missing_fields + candidate.missing_fields
    if state.knowledge:
        missing += state.knowledge.missing_fields + state.knowledge.conflicts
    if missing:
        raise ValueError("Unresolved information: " + "; ".join(missing))
    for field in ("platform", "polarization", "wavelength_min_um", "wavelength_max_um"):
        if getattr(req, field) is None:
            raise ValueError(f"Missing requirement: {field}")
    if req.other_constraints:
        raise ValueError("Unsupported constraints require clarification: " + "; ".join(req.other_constraints))
    if candidate.geometry != "straight":
        raise ValueError("unsupported_geometry: PC workflow has no taper")
    if candidate.platform.casefold() != req.platform.casefold():
        raise ValueError("Candidate platform differs from requirement")
    if candidate.polarization != "2D_Ez_ODD_Z" or candidate.polarization != req.polarization:
        raise ValueError("Only explicit 2D_Ez_ODD_Z is supported; TE/TM mapping needs a profile")
    known = {e.evidence_id for e in state.evidence}
    if not candidate.evidence_ids or not set(candidate.evidence_ids) <= known:
        raise ValueError("Candidate needs existing retrieval evidence IDs")
    for origin in candidate.origins.values():
        if not set(origin.evidence_ids) <= known:
            raise ValueError("Unknown evidence ID in parameter origin")
        if origin.kind == "reference" and not origin.evidence_ids:
            raise ValueError("Reference parameter needs evidence")
        if origin.kind in {"proposed", "derived"} and not origin.explanation:
            raise ValueError("Proposed/derived parameter needs an explanation")

    params = {}
    for profile in (state.profile, state.simulation_profile):
        if not profile:
            continue
        if profile.get("platform") and profile["platform"].casefold() != req.platform.casefold():
            raise ValueError("Selected platform profile does not match requirements")
        if profile.get("polarization") != req.polarization:
            raise ValueError("Selected profile polarization does not match requirements")
        params.update(profile["parameters"])
    for key, value in candidate.parameters.items():
        if key in params and value != params[key]:
            raise ValueError(f"Candidate cannot silently override profile field: {key}")
        if key not in params and key not in candidate.origins:
            raise ValueError(f"Missing provenance for {key}")
        params[key] = value
    band = {"wavelength_min_um": req.wavelength_min_um, "wavelength_max_um": req.wavelength_max_um}
    for key, value in {**band, **req.fixed_parameters}.items():
        if key in params and not math.isclose(float(params[key]), value, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"Candidate changed fixed requirement: {key}")
        params[key] = value
    return MMIParameters.model_validate(params).model_dump()

