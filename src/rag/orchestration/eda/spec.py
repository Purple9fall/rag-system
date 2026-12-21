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
        self.device = {**DEFAULT_DEVICE, **self.device}


def evaluate_spec(metrics: dict, spec: DesignSpec | dict) -> dict:
    """So metric với spec. `objective` = excess loss + imbalance (dB), càng nhỏ càng tốt."""
    s = spec if isinstance(spec, dict) else spec.__dict__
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
        "objective": round(metrics["excess_loss_db"] + metrics["imbalance_db"], 4),
    }
