"""Yêu cầu thiết kế và kiểm tra metric so với yêu cầu."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .metrics import bandwidth_nm

# Giá trị mặc định lấy từ scripts/run_solver.py (meep-mmi-2x2). core_index=2.85 là chiết
# suất hiệu dụng GIẢ ĐỊNH của mô hình 2D, không phải chiết suất vật liệu đã kiểm chứng.
DEFAULT_DEVICE = {
    "mmi_width_um": 4.0,
    "wg_width_nm": 500.0,
    "core_index": 2.85,
    "cladding_index": 1.444,
    "resolution": 20,
    "num_wavelengths": 7,
    "port_length_um": 3.5,
    "pml_um": 1.0,
}


@dataclass
class DesignSpec:
    max_excess_loss_db: float = 1.0
    max_imbalance_db: float = 1.0
    min_bandwidth_nm: float | None = None
    center_wavelength_um: float = 1.55
    wavelength_span_um: float = 0.1
    metric_scope: str = "center"
    bandwidth_contains_center: bool = False
    max_insertion_loss_db: float | None = None
    max_phase_error_deg: float | None = None
    min_return_loss_db: float | None = None
    n_images: int = 2
    interference: str = "paired"
    device: dict = field(default_factory=lambda: dict(DEFAULT_DEVICE))

    def __post_init__(self):
        for name in ("max_excess_loss_db", "max_imbalance_db", "center_wavelength_um", "wavelength_span_um"):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
        if self.wavelength_span_um <= 0 or self.center_wavelength_um - self.wavelength_span_um / 2 <= 0.2:
            raise ValueError("Invalid wavelength band")
        if self.min_bandwidth_nm is not None and (not math.isfinite(self.min_bandwidth_nm) or self.min_bandwidth_nm < 0):
            raise ValueError("min_bandwidth_nm must be finite and nonnegative")
        if self.interference not in {"paired", "general"}:
            raise ValueError("Invalid interference type")
        if self.metric_scope not in {"center", "band"}:
            raise ValueError("metric_scope must be center or band")
        for name in ('max_insertion_loss_db','max_phase_error_deg','min_return_loss_db'):
            value=getattr(self,name)
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError(f'{name} must be finite and positive')
        if self.min_bandwidth_nm is not None and self.min_bandwidth_nm > self.wavelength_span_um*1000+1e-6:
            raise ValueError('Requested bandwidth exceeds sweep')
        self.device = {**DEFAULT_DEVICE, **self.device}


def evaluate_spec(metrics: dict, spec: DesignSpec | dict) -> dict:
    """Minimize the worst normalized requirement; J <= 1 means every check passes."""
    s = spec if isinstance(spec, dict) else spec.__dict__
    if s.get('bandwidth_contains_center') or any(s.get(k) is not None for k in ('max_insertion_loss_db','max_phase_error_deg','min_return_loss_db')):
        return evaluate_extended(metrics,s)
    suffix = "_worst" if s.get("metric_scope", "center") == "band" else ""
    metrics = {**metrics, **{k: metrics[k + suffix] for k in ("excess_loss_db", "imbalance_db")}}
    if any(not math.isfinite(metrics[k]) for k in ("excess_loss_db", "imbalance_db")):
        raise ValueError("Nonfinite simulation metrics")
    checks = [
        {"name": "excess_loss_db", "value": metrics["excess_loss_db"],
         "limit": s["max_excess_loss_db"], "ok": metrics["excess_loss_db"] <= s["max_excess_loss_db"]},
        {"name": "imbalance_db", "value": metrics["imbalance_db"],
         "limit": s["max_imbalance_db"], "ok": metrics["imbalance_db"] <= s["max_imbalance_db"]},
    ]
    if s.get("min_bandwidth_nm") is not None:
        sp = metrics["spectrum"]
        bw = bandwidth_nm(sp["wavelengths_um"], sp["excess_loss_db"], sp["imbalance_db"],
                          s["max_excess_loss_db"], s["max_imbalance_db"])
        checks.append({"name": "bandwidth_nm", "value": bw, "limit": s["min_bandwidth_nm"],
                       "ok": bw >= s["min_bandwidth_nm"]})
    return {
        "passed": all(c["ok"] for c in checks),
        "checks": checks,
        "metric_scope": s.get("metric_scope", "center"),
        "objective": max(1 + ((c["limit"] - c["value"]) if c["name"] == "bandwidth_nm"
                              else (c["value"] - c["limit"])) / max(c["limit"], 1e-3) for c in checks),
    }


def evaluate_extended(metrics, spec):
    """Find a center-containing window; missing requested measurements fail explicitly."""
    sp=metrics['spectrum']; wls=sp['wavelengths_um']; n=len(wls)
    definitions=[('excess_loss_db','max_excess_loss_db',False),('imbalance_db','max_imbalance_db',False),
                 ('insertion_loss_db','max_insertion_loss_db',False),('phase_error_deg','max_phase_error_deg',False),
                 ('return_loss_db','min_return_loss_db',True)]
    definitions=[d for d in definitions if spec.get(d[1]) is not None]
    ratios=[]
    for metric,limit,lower in definitions:
        values=sp[metric]
        if len(values)!=n or any(not math.isfinite(v) for v in values):
            raise ValueError(f'Invalid {metric} spectrum')
        threshold=spec[limit]
        # Reflection ratio has a physically useful scale, unlike RL_min/RL.
        ratios.append([10**((threshold-v)/10) if lower else 1+(v-threshold)/max(threshold,.001) for v in values])
    scores=[max(row[i] for row in ratios) for i in range(n)]
    center=spec['center_wavelength_um']
    left=max((i for i,w in enumerate(wls) if w<=center),default=0)
    right=min((i for i,w in enumerate(wls) if w>=center),default=n-1)
    if not wls[0]<=center<=wls[-1]: raise ValueError('Center outside measured spectrum')
    mask=[v<=1 for v in scores]; lo,hi=left,right
    if all(mask[i] for i in range(left,right+1)):
        while lo>0 and mask[lo-1]:lo-=1
        while hi<n-1 and mask[hi+1]:hi+=1
        bw=(wls[hi]-wls[lo])*1000
    else: bw=0.
    required=spec.get('min_bandwidth_nm')
    if required is not None:
        windows=[(max(scores[a:b+1]),a,b) for a in range(left+1) for b in range(right,n)
                 if (wls[b]-wls[a])*1000>=required-1e-6]
        if not windows: raise ValueError('Insufficient wavelength coverage for requested bandwidth')
        score,a,b=min(windows)
    elif spec.get('metric_scope')=='band': a,b=0,n-1;score=max(scores)
    else: a,b=left,right;score=max(scores[a:b+1])
    checks=[]
    for metric,limit,lower in definitions:
        value=(min if lower else max)(sp[metric][a:b+1])
        checks.append(dict(name=metric,value=value,limit=spec[limit],ok=value>=spec[limit] if lower else value<=spec[limit]))
    if required is not None: checks.append(dict(name='bandwidth_nm',value=bw,limit=required,ok=bw>=required-1e-6))
    return dict(passed=all(c['ok'] for c in checks),checks=checks,objective=score,
                metric_scope='center_window' if required is not None else spec['metric_scope'],
                bandwidth_nm=bw,pass_mask=mask,selected_interval_um=[wls[a],wls[b]])
