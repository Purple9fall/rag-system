"""Immutable requirements and explicit geometry freedom for agent-led design.

Accepted starting assumptions are not fabrication requirements. Materials and
performance targets remain fixed throughout a campaign; geometry freedom is
recorded separately and every tool proposal is checked against this contract.
"""
from __future__ import annotations

from dataclasses import asdict
import json
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .eda.constraints import FabConstraints, check_candidate
from .eda.formulas import estimate_mmi
from .eda.spec import DesignSpec

GEOMETRY = ('mmi_length_um', 'mmi_width_um', 'wg_width_nm', 'input_offset_um', 'output_offset_um', 'port_length_um')
# Engineering exploration envelope, not a claim about a particular PDK.
DEFAULT_BOUNDS = {'mmi_length_um': (2., 300.), 'mmi_width_um': (1.2, 20.),
                  'wg_width_nm': (200., 5000.), 'input_offset_um': (.100001, 9.9),
                  'output_offset_um': (.100001, 9.9), 'port_length_um': (2., 25.)}


class Hypothesis(BaseModel):
    """An unverified testable claim; citations are optional, measurements are not."""
    model_config = ConfigDict(extra='forbid', frozen=True, allow_inf_nan=False)
    statement: str = Field(min_length=1)
    experiment: str = Field(min_length=1)
    expected_metric: str = Field(min_length=1)
    expected_direction: Literal['decrease', 'increase', 'at_most', 'at_least']
    success_threshold: float
    evidence_refs: tuple[str, ...] = ()
    status: Literal['untested', 'supported', 'rejected', 'inconclusive'] = 'untested'

    @model_validator(mode='after')
    def nonblank(self):
        if any(not getattr(self, k).strip() for k in ('statement', 'experiment', 'expected_metric')):
            raise ValueError('Hypothesis needs a claim, experiment and measurable metric')
        return self


class DesignContract(BaseModel):
    """JSON snapshots prevent nested mutable dictionaries from altering the contract."""
    model_config = ConfigDict(extra='forbid', frozen=True)
    requirements_json: str
    materials_json: str
    initial_geometry_json: str
    locked_geometry_json: str
    bounds_json: str
    solver_defaults_json: str
    provenance_json: str

    @property
    def requirements(self): return json.loads(self.requirements_json)
    @property
    def materials(self): return json.loads(self.materials_json)
    @property
    def initial_geometry(self): return json.loads(self.initial_geometry_json)
    @property
    def locked_geometry(self): return json.loads(self.locked_geometry_json)
    @property
    def bounds(self): return json.loads(self.bounds_json)
    @property
    def solver_defaults(self): return json.loads(self.solver_defaults_json)
    @property
    def provenance(self): return json.loads(self.provenance_json)

    @classmethod
    def from_spec(cls, spec: DesignSpec, receipt: dict | None = None):
        raw = asdict(spec)
        device = raw.pop('device')
        est = estimate_mmi(device['mmi_width_um'], device['core_index'], spec.center_wavelength_um,
                           device['cladding_index'], spec.n_images, spec.interference)
        initial = {k: device[k] for k in GEOMETRY if k in device}
        initial.setdefault('mmi_length_um', est['mmi_length_um'])
        initial.setdefault('input_offset_um', est['port_offset_um'])
        initial.setdefault('output_offset_um', est['port_offset_um'])
        sources = (receipt or {}).get('sources', {})
        locked = {k: v for k, v in initial.items()
                  if (receipt is None and k in device) or sources.get(k, {}).get('kind') == 'user'}
        bounds = dict(DEFAULT_BOUNDS)
        for k, v in locked.items(): bounds[k] = (v, v)
        materials = {k: device[k] for k in ('core_index', 'cladding_index')}
        solver = {k: v for k, v in device.items() if k not in GEOMETRY and k not in materials}
        solver.update(wavelength_min_um=round(spec.center_wavelength_um-spec.wavelength_span_um/2, 6),
                      wavelength_max_um=round(spec.center_wavelength_um+spec.wavelength_span_um/2, 6))
        payload = dict(requirements=raw, materials=materials, initial_geometry=initial,
                       locked_geometry=locked, bounds=bounds, solver_defaults=solver,
                       provenance={'geometry_sources': {k: sources.get(k, {'kind': 'legacy_fixed' if k in locked else 'analytic_start'}) for k in initial},
                                   'bounds_basis': 'engineering_exploration_envelope_not_PDK'})
        return cls(**{k+'_json': json.dumps(v, sort_keys=True, allow_nan=False) for k,v in payload.items()})

    def initial_candidate(self):
        return {**self.solver_defaults, **self.materials, **self.initial_geometry}

    def validate_candidate(self, params: dict, *, verification: bool = False):
        candidate = {**self.initial_candidate(), **params}
        for k, v in self.locked_geometry.items():
            if candidate.get(k) != v: raise ValueError(f'User-locked geometry cannot change: {k}')
        for k, v in self.materials.items():
            if candidate.get(k) != v: raise ValueError(f'Material cannot change within campaign: {k}')
        for k, v in self.solver_defaults.items():
            if candidate.get(k) != v and not (verification and k in {'resolution', 'num_wavelengths', 'pml_um', 'dft_time'}):
                raise ValueError(f'Solver/measurement configuration cannot change in search: {k}')
        for k, (lo, hi) in self.bounds.items():
            value = candidate.get(k)
            if not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError(f'{k} outside exploration bounds [{lo}, {hi}]')
        violations = check_candidate(candidate, FabConstraints())
        if violations: raise ValueError('; '.join(violations))
        return candidate


def from_spec(spec: DesignSpec, receipt: dict | None = None) -> DesignContract:
    return DesignContract.from_spec(spec, receipt)
