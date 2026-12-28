"""Technology metadata and an explicit validity gate for reduced 2D models."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class TechnologyStack(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    name: str = 'mentor_sin350'
    substrate: str = 'Si'
    box_material: str = 'SiO2'
    box_thickness_um: float = Field(6.,gt=0)
    core_material: str = 'SiN'
    core_thickness_nm: float = Field(350.,gt=0)
    center_wavelength_um: float = Field(1.55,gt=0)
    upper_cladding: str | None = None
    polarization: Literal['TE0','TM0'] | None = None
    material_source: str | None = None
    effective_index: float | None = Field(None,gt=1)
    effective_cladding_index: float | None = Field(None,ge=1)
    calibration_source: str | None = None
    polarization_mapping_source: str | None = None
    reduced_polarization: Literal["Ez_ODD_Z"] = "Ez_ODD_Z"
    calibration_geometry: dict = Field(default_factory=dict)
    loss_definition: Literal['excess_total','per_branch'] | None = None
    confirmed: bool = False

    def unresolved(self):
        names=('upper_cladding','polarization','material_source','effective_index',
               'effective_cladding_index','calibration_source','polarization_mapping_source','loss_definition')
        missing=[k for k in names if getattr(self,k) is None or getattr(self,k)=='']
        if not self.confirmed:missing.append('confirmed')
        return missing

    def validate_reduction(self,params):
        if self.unresolved():raise ValueError('Technology unresolved: '+', '.join(self.unresolved()))
        if self.effective_index<=self.effective_cladding_index:raise ValueError('Invalid calibrated indices')
        if params['core_index']!=self.effective_index or params['cladding_index']!=self.effective_cladding_index:
            raise ValueError('Solver indices differ from technology calibration')
        if 'wavelength_min_um' in params and 'wavelength_max_um' in params:
            if abs((params['wavelength_min_um']+params['wavelength_max_um'])/2-self.center_wavelength_um)>1e-6:
                raise ValueError('Source band differs from calibrated center')
        for key,value in self.calibration_geometry.items():
            if params.get(key)!=value:raise ValueError('Outside calibration geometry: '+key)
        return self


def apply_technology(spec, receipt, path):
    """Attach an explicitly confirmed technology file, preserving user constraints."""
    from pathlib import Path
    from dataclasses import asdict
    import hashlib,json
    tech=TechnologyStack.model_validate_json(Path(path).read_text())
    if tech.unresolved():raise ValueError('Technology unresolved: '+', '.join(tech.unresolved()))
    if spec.center_wavelength_um!=tech.center_wavelength_um:raise ValueError('Technology wavelength mismatch')
    if tech.name=='mentor_sin350':
        if (tech.substrate,tech.box_material,tech.box_thickness_um,tech.core_material,tech.core_thickness_nm)!=('Si','SiO2',6.,'SiN',350.):
            raise ValueError('Stack differs from mentor Si/BOX6/SiN350')
        if spec.max_imbalance_db>.2 or spec.min_bandwidth_nm is None or spec.min_bandwidth_nm<80:
            raise ValueError('Mentor profile requires imbalance <=0.2 dB and bandwidth >=80 nm')
        if tech.loss_definition=='per_branch':
            raise ValueError('Mentor IL<0.5 dB per branch conflicts with passive 50:50; clarify target')
        if spec.max_excess_loss_db>.5:raise ValueError('Confirmed total excess-loss target must be <=0.5 dB')
    for key,value in [('core_index',tech.effective_index),('cladding_index',tech.effective_cladding_index)]:
        if (receipt or {}).get('sources',{}).get(key,{}).get('kind')=='user' and spec.device[key]!=value:
            raise ValueError('Technology conflicts with user requirement: '+key)
    device={**spec.device,'core_index':tech.effective_index,'cladding_index':tech.effective_cladding_index,'technology':tech.model_dump()}
    tech.validate_reduction(device)
    spec.device=device
    if receipt is not None:
        receipt['technology_file']=str(path)
        receipt['confirmed_spec']=asdict(spec)
        receipt['spec_sha256']=hashlib.sha256(json.dumps(asdict(spec),sort_keys=True).encode()).hexdigest()
    return spec
