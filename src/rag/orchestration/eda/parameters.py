"""Meep 2x2 API contract shared by the design graph and manual form."""
from pydantic import BaseModel, ConfigDict, Field, model_validator


class MMIParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mmi_length_um: float = Field(ge=2, le=300)
    mmi_width_um: float = Field(ge=1.2, le=50)
    wg_width_nm: float = Field(gt=100, le=5000)
    input_offset_um: float = Field(gt=0.1, le=20)
    output_offset_um: float = Field(gt=0.1, le=20)
    port_length_um: float = Field(3.5, ge=2, le=25)
    wavelength_min_um: float = Field(gt=0.2, le=20)
    wavelength_max_um: float = Field(gt=0.2, le=20)
    num_wavelengths: int = Field(strict=True, ge=3, le=101)
    core_index: float = Field(gt=1, le=10)
    cladding_index: float = Field(ge=1, le=5)
    resolution: int = Field(strict=True, ge=10, le=60)
    pml_um: float = Field(1.0, ge=0.5, le=4)
    compute_transmission_matrix: bool = True
    save_plot: bool = True
    dft_time: float = Field(400.,ge=100,le=10000)
    technology: dict | None = None

    @model_validator(mode="after")
    def geometry_checks(self):
        if self.wavelength_max_um <= self.wavelength_min_um:
            raise ValueError("Invalid wavelength band")
        if self.core_index <= self.cladding_index:
            raise ValueError("core_index must exceed cladding_index")
        if self.technology:
            from .technology import TechnologyStack
            TechnologyStack.model_validate(self.technology).validate_reduction(self.model_dump())
        w = self.wg_width_nm / 1000
        for offset in (self.input_offset_um, self.output_offset_um):
            if 2 * offset - w < 0.1 - 1e-9:
                raise ValueError("Port edge gap must be at least 0.1 um")
            if offset + w / 2 > self.mmi_width_um / 2 + 1e-9:
                raise ValueError("Ports extend beyond MMI width")
        return self

