"""W/L-only contract and simulator for the explicitly assumed nominal 3D SiN stack."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable

from .extended_metrics import extended_metrics
from .simulators import _failed


@dataclass
class SiNBaselineContract:
    profile: dict
    sha256: str

    @classmethod
    def load(cls, path):
        raw = Path(path).read_bytes()
        profile = json.loads(raw)
        if profile.get("workflow") != "meep_sin_mmi_3d":raise ValueError("Expected explicit 3D SiN workflow")
        if set(profile["design_space"]["variables"]) != {"mmi_width_um","mmi_length_um"}:
            raise ValueError("Baseline search must expose W and L")
        fixed = profile["fixed_parameters"]
        if any(k in fixed for k in ("mmi_width_um","mmi_length_um","core_index","cladding_index")):
            raise ValueError("W/L are free variables and manual 2D indices are not allowed")
        for key, value in (("core_thickness_nm",350),("box_thickness_um",6.),("center_wavelength_um",1.55),
                           ("material_model","library_frozen_at_center"),("upper_cladding","silica"),("polarization","TE0")):
            if fixed.get(key)!=value:raise ValueError("Unexpected baseline technology: "+key)
        bounds = profile["design_space"]["bounds"]
        if set(bounds)!={"mmi_width_um","mmi_length_um"}:raise ValueError("Only W/L search bounds are supported")
        if any(len(v)!=2 or not all(math.isfinite(x) for x in v) or v[0]>=v[1] for v in bounds.values()):
            raise ValueError("Invalid W/L bounds")
        if not 5<=bounds["mmi_width_um"][0]<bounds["mmi_width_um"][1]<=20:
            raise ValueError("Width bounds exceed backend geometry envelope")
        if not 2<=bounds["mmi_length_um"][0]<bounds["mmi_length_um"][1]<=300:
            raise ValueError("Length bounds exceed backend geometry envelope")
        contract=cls(profile,hashlib.sha256(raw).hexdigest())
        contract.candidate(profile["design_space"]["initial"])
        return contract

    @property
    def bounds(self):return self.profile["design_space"]["bounds"]

    def candidate(self, variables):
        if set(variables)!={"mmi_width_um","mmi_length_um"}:raise ValueError("Supply W/L only; technology is fixed by profile")
        for key,value in variables.items():
            lo,hi=self.bounds[key]
            if not isinstance(value,(int,float)) or isinstance(value,bool) or not math.isfinite(value) or not lo<=value<=hi:
                raise ValueError("Design variable outside bounds: "+key)
        return {**self.profile["fixed_parameters"],**variables,"stage":"fdtd"}

    def evaluation_spec(self):
        fixed=self.profile["fixed_parameters"]
        return {**self.profile["target_metrics"],**self.profile["optional_metric_limits"],
                "center_wavelength_um":1.55,"wavelength_span_um":fixed["wavelength_max_um"]-fixed["wavelength_min_um"],
                "metric_scope":"band","bandwidth_contains_center":True}

    def resource_estimate(self, params):
        sizes=(params["mmi_length_um"]+2*(params["port_length_um"]+params["pml_um"]),
               params["mmi_width_um"]+2*(params["side_padding_um"]+params["pml_um"]),
               6.+.35+params["substrate_depth_um"]+params["upper_padding_um"]+2*params["pml_um"])
        cells=math.prod(math.ceil(size*params["resolution"]) for size in sizes)
        return {"estimated_yee_cells":cells,"max_grid_cells":params["max_grid_cells"],
                "EH_storage_lower_bound_bytes":cells*6*8,"within_grid_limit":cells<=params["max_grid_cells"]}


class SiNMMI3DSimulator:
    name="meep-sin3d"

    def __init__(self, settings: Any = None, runner: Callable[...,dict] | None = None):
        self.settings,self.runner=settings,runner

    def simulate(self, params):
        if params.get("stage")!="fdtd":return _failed("Geometry/modes/smoke results cannot train BO")
        try:
            if self.runner is None:
                from rag.integrations.meep_tools import run_meep_sin_mmi_3d
                runner=run_meep_sin_mmi_3d
            else:runner=self.runner
            job=runner(settings=self.settings,download_artifacts=True,**params)
        except Exception as exc:return _failed(f"sin3d: {type(exc).__name__}: {exc}",{"stop_retry":True})
        if job.get("status")!="succeeded":
            return _failed(f"sin3d: {job.get('status')}: {job.get('error')}",
                           {"job_id":job.get("job_id"),"stop_retry":job.get("status") not in {"failed","cancelled"}})
        try:
            files={Path(path).name:Path(path) for path in job.get("local_artifacts",[])}
            setup=json.loads(files["sin_mmi_setup.json"].read_text())
            data=json.loads(files["sin_mmi_fdtd.json"].read_text())
            if setup["validation_scope"]!="nominal_full_stack_3d_frozen_material_unconverged":
                raise ValueError("Not a complete nominal 3D FDTD result")
            if any(setup["parameters"].get(k)!=v for k,v in params.items()):raise ValueError("Artifact parameters differ from requested job")
            spectra=data["spectra"]
            if len(spectra["wavelengths_um"])!=params["num_wavelengths"]:
                raise ValueError("Spectrum sample count differs from requested job")
            if not spectra["wavelengths_um"][0]<=params["wavelength_min_um"]+1e-6 or not spectra["wavelengths_um"][-1]>=params["wavelength_max_um"]-1e-6:
                raise ValueError("Spectrum does not cover requested band")
            for bar,cross,reflection in (("T31","T41","R11"),("T42","T32","R22")):
                if any(b+c+r>1.02 for b,c,r in zip(spectra[bar],spectra[cross],spectra[reflection])):
                    raise ValueError("Fundamental transmitted+reflected power exceeds passive normalization tolerance 1.02")
            if any(not math.isfinite(t) or not .9<=t<=1.1 for row in data["reference_through"] for t in row):
                raise ValueError("Straight reference transmission outside nominal diagnostic tolerance [0.9,1.1]")
            metrics=extended_metrics(spectra,center_um=1.55,coefficients=data["transmission_matrix_2x2"]["spectra"])
            coefficients=data["transmission_matrix_2x2"]["spectra"]
            for input_id,bar,cross in ((1,"S31","S41"),(2,"S42","S32")):
                phases=[]
                for b,c in zip(coefficients[bar],coefficients[cross]):
                    relative=complex(c["real"],c["imag"])*complex(b["real"],b["imag"]).conjugate()
                    phases.append(math.degrees(math.atan2(relative.imag,relative.real)))
                metrics["spectrum"][f"cross_bar_phase_input_{input_id}_deg"]=phases
        except (KeyError,OSError,ValueError,TypeError,IndexError) as exc:
            return _failed(f"sin3d: invalid artifacts: {exc}",{"job_id":job.get("job_id")})
        return {"status":"ok","metrics":metrics,"error":None,
                "meta":{"job_id":job.get("job_id"),"backend":self.name,"synthetic":False,
                        "validation_scope":setup["validation_scope"],"ready_for_signoff":False,
                        "materials":setup["materials"],"assumptions":setup["assumptions"],"power_scope":"fundamental_modal",
                        "diagnostic_gates":"Tbar+Tcross+R<=1.02; reference through within [0.9,1.1]; not convergence proof",
                        "local_artifacts":job.get("local_artifacts",[])}}
