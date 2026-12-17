"""Typed agent contracts. Physical defaults must come from explicit profiles."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Requirements(Contract):
    device: Literal["mmi_2x2"] = "mmi_2x2"
    platform: str | None = None
    wavelength_min_um: float | None = Field(None, gt=0.2, le=20)
    wavelength_max_um: float | None = Field(None, gt=0.2, le=20)
    polarization: str | None = None
    scope: Literal["center", "band"] = "band"
    max_imbalance_db: float | None = Field(None, ge=0)
    max_excess_loss_db: float | None = Field(None, ge=0)
    target_bar_fraction: float | None = Field(None, ge=0, le=1)
    split_tolerance: float | None = Field(None, ge=0, le=1)
    fixed_parameters: dict[str, float] = Field(default_factory=dict)
    other_constraints: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def ordered_band(self):
        if (self.wavelength_min_um is not None and self.wavelength_max_um is not None
                and self.wavelength_max_um <= self.wavelength_min_um):
            raise ValueError("wavelength_max_um must exceed wavelength_min_um")
        return self


class Evidence(Contract):
    evidence_id: str
    doc_id: str
    chunk_id: str
    chunk_index: int
    file_name: str
    text: str
    content_scope: str = "unknown"
    doi: str | None = None
    url: str | None = None


class KnowledgeResult(Contract):
    summary: str
    evidence_ids: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class Origin(Contract):
    kind: Literal["user", "reference", "derived", "proposed", "profile"]
    evidence_ids: list[str] = Field(default_factory=list)
    explanation: str = ""


class Candidate(Contract):
    workflow: Literal["meep_mmi_2x2"] = "meep_mmi_2x2"
    platform: str
    polarization: str
    geometry: Literal["straight", "tapered"] = "straight"
    parameters: dict[str, Any]
    origins: dict[str, Origin]
    evidence_ids: list[str]
    assumptions: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class MMIParameters(Contract):
    mmi_length_um: float = Field(ge=2, le=300)
    mmi_width_um: float = Field(ge=1.2, le=50)
    wg_width_nm: float = Field(gt=100, le=5000)
    input_offset_um: float = Field(gt=0.1, le=20)
    output_offset_um: float = Field(gt=0.1, le=20)
    port_length_um: float = Field(ge=2, le=25)
    wavelength_min_um: float = Field(gt=0.2, le=20)
    wavelength_max_um: float = Field(gt=0.2, le=20)
    num_wavelengths: int = Field(strict=True, ge=3, le=101)
    core_index: float = Field(gt=1, le=10)
    cladding_index: float = Field(ge=1, le=5)
    resolution: int = Field(strict=True, ge=10, le=60)
    pml_um: float = Field(ge=0.5, le=4)
    compute_transmission_matrix: bool = True
    save_plot: bool = True

    @model_validator(mode="after")
    def geometry_checks(self):
        if self.wavelength_max_um <= self.wavelength_min_um:
            raise ValueError("Invalid wavelength band")
        if self.core_index <= self.cladding_index:
            raise ValueError("core_index must exceed cladding_index")
        w = self.wg_width_nm / 1000
        for offset in (self.input_offset_um, self.output_offset_um):
            if 2 * offset - w < 0.1 - 1e-9:
                raise ValueError("Port edge gap must be at least 0.1 um")
            if offset + w / 2 > self.mmi_width_um / 2 + 1e-9:
                raise ValueError("Ports extend beyond MMI width")
        return self


class Limits(Contract):
    max_retrievals: int = Field(3, ge=1, le=10)
    max_jobs: int = Field(1, ge=1, le=1)
    max_llm_calls: int = Field(30, ge=1, le=100)
    max_repairs: int = Field(2, ge=0, le=5)
    session_seconds: int = Field(2700, ge=30)


class RunState(Contract):
    version: int = 1
    run_id: str
    request: str
    created_at: str = Field(default_factory=now)
    deadline: str
    status: str = "received"
    plan_only: bool = False
    manual_simulation: bool = False
    requirements: Requirements | None = None
    knowledge: KnowledgeResult | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    candidate: Candidate | None = None
    parameters: dict[str, Any] | None = None
    profile: dict[str, Any] = Field(default_factory=dict)
    simulation_profile: dict[str, Any] = Field(default_factory=dict)
    limits: Limits = Field(default_factory=Limits)
    retrievals: int = 0
    retrieval_queries: list[str] = Field(default_factory=list)
    llm_calls: int = 0
    repairs: int = 0
    jobs_submitted: int = 0
    job_id: str | None = None
    server: str | None = None
    fingerprint: str | None = None
    job: dict[str, Any] | None = None
    evaluation: dict[str, Any] | None = None
    explanation: str | None = None
    questions: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    artifact_dir: str | None = None
    local_artifacts: list[str] = Field(default_factory=list)
    artifact_errors: list[str] = Field(default_factory=list)

