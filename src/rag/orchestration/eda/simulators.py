"""Simulator cho vòng kín: một giao diện, hai backend.

Giao diện: `simulate(params) -> {"status": "ok"|"failed", "metrics": dict|None,
"meta": dict, "error": str|None}`.

params gồm: mmi_length_um, mmi_width_um, wg_width_nm, input_offset_um, output_offset_um,
wavelength_min_um, wavelength_max_um, num_wavelengths, core_index, cladding_index, resolution.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable, Protocol

from ..errors import redact
from .formulas import estimate_mmi
from .metrics import metrics_from_spectra, metrics_from_mmi_spectra
from .parameters import MMIParameters
from .extended_metrics import extended_metrics


class Simulator(Protocol):
    name: str

    def simulate(self, params: dict) -> dict: ...


def _linspace(a: float, b: float, n: int) -> list[float]:
    if n <= 1:
        return [a]
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def _failed(message: str, meta: dict | None = None) -> dict:
    return {"status": "failed", "metrics": None, "meta": meta or {}, "error": redact(message)}


class SyntheticMMISimulator:
    """Mô hình TỔNG HỢP để kiểm thử vòng lặp, KHÔNG phải vật lý.

    Tối ưu giả lập nằm lệch so với công thức giải tích (`hidden_length_factor`), để vòng lặp
    có việc phải tìm. Đừng dùng kết quả này cho quyết định thiết kế.
    """

    name = "synthetic"

    def __init__(self, interference: str = "paired", hidden_length_factor: float = 0.85):
        self.interference = interference
        self.hidden_length_factor = hidden_length_factor

    def simulate(self, params: dict) -> dict:
        try:
            wl_min, wl_max = params["wavelength_min_um"], params["wavelength_max_um"]
            wl_c = (wl_min + wl_max) / 2
            est = estimate_mmi(params["mmi_width_um"], params["core_index"], wl_c,
                               params.get("cladding_index"), 2, self.interference)
            ideal_len = est["mmi_length_um"] * self.hidden_length_factor
            ideal_off = est["port_offset_um"]
            wls = _linspace(wl_min, wl_max, int(params.get("num_wavelengths", 7)))
            e_in = (params["input_offset_um"] - ideal_off) / ideal_off
            e_out = (params["output_offset_um"] - ideal_off) / ideal_off
            t_bar, t_cross = [], []
            for wl in wls:
                l_opt = ideal_len * wl_c / wl
                e_l = (params["mmi_length_um"] - l_opt) / l_opt
                el_db = 0.15 + 40 * e_l**2 + 4 * (e_in**2 + e_out**2)
                imb_db = 0.05 + 25 * e_l**2 + 3 * (e_in**2 + e_out**2)
                total = 10 ** (-el_db / 10)
                r = 10 ** (-imb_db / 10)  # T_cross / T_bar
                t_bar.append(total / (1 + r))
                t_cross.append(total * r / (1 + r))
            sp = dict(wavelengths_um=wls, T31=t_bar,T41=t_cross,T42=t_bar,T32=t_cross,
                      R11=[.001 + .005*(e_in**2+e_out**2)]*len(wls),
                      R22=[.001 + .005*(e_in**2+e_out**2)]*len(wls))
            phase = math.radians(90+10*(e_in+e_out))
            coefficients = {k:[complex(math.sqrt(v),0) * (complex(math.cos(phase),math.sin(phase)) if k in ('S41','S32') else 1) for v in sp[k.replace('S','T')]] for k in ('S31','S41','S32','S42')}
            metrics = extended_metrics(sp,center_um=wl_c,coefficients=coefficients)
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            return _failed(f"synthetic: tham số không hợp lệ: {exc}")
        return {"status": "ok", "metrics": metrics, "error": None,
                "meta": {"synthetic": True,
                         "warning": "Kết quả TỔNG HỢP để thử vòng lặp, không phải mô phỏng vật lý."}}


class MeepMMI2x2Simulator:
    """Gọi workflow `meep_mmi_2x2` trên máy Windows (qua rag.integrations.meep_tools).

    Đọc phổ T31/T41/T32/T42 (hai cổng vào) từ artifact `mmi_2x2_results.json` đã tải về.
    """

    name = "meep"
    ARTIFACT = "mmi_2x2_results.json"

    def __init__(self, settings: Any = None, runner: Callable[..., dict] | None = None):
        self.settings = settings
        self._runner = runner

    def _run(self, **kwargs: Any) -> dict:
        if self._runner is not None:
            return self._runner(**kwargs)
        from rag.integrations.meep_tools import run_meep_mmi_2x2  # import muộn: cần cấu hình EDA

        return run_meep_mmi_2x2(settings=self.settings, **kwargs)

    def simulate(self, params: dict) -> dict:
        try:
            validated = MMIParameters.model_validate(params).model_dump()
            # Phase metrics require the complex fundamental-mode transmission coefficients.
            validated["compute_transmission_matrix"] = params.get("compute_transmission_matrix", True)
            job = self._run(**validated, download_artifacts=True)
        except Exception as exc:
            # A timeout or lost response may leave a remote job running.
            return _failed(f"meep: {type(exc).__name__}: {exc}", {"stop_retry": True})
        if job.get("status") != "succeeded":
            return _failed(f"meep: job {job.get('status')}: {job.get('error') or job.get('warnings')}",
                           {"job_id": job.get("job_id"), "stop_retry": job.get("status") not in {"failed", "cancelled"}})
        path = next((Path(p) for p in job.get("local_artifacts", []) if Path(p).name == self.ARTIFACT), None)
        if path is None or not path.is_file():
            return _failed(f"meep: không thấy artifact {self.ARTIFACT}", {"job_id": job.get("job_id")})
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            sp = data["spectra"]
            wl_c = (params["wavelength_min_um"] + params["wavelength_max_um"]) / 2
            # Restrict bandwidth measurements to the requested interval (Meep may use a wider frequency span).
            lo, hi = params["wavelength_min_um"], params["wavelength_max_um"]
            wls = sp["wavelengths_um"]
            if len(wls) < 3 or wls[0] > lo + 1e-5 or wls[-1] < hi - 1e-5:
                raise ValueError("Phổ không bao phủ dải bước sóng yêu cầu")
            indices = [i for i, wl in enumerate(wls) if lo - 1e-5 <= wl <= hi + 1e-5]
            if not indices:
                raise ValueError("Không có mẫu trong dải bước sóng yêu cầu")
            scoped = {key: [sp[key][i] for i in indices] for key in ("wavelengths_um", "T31", "T41", "T32", "T42")}
            for key in ('R11','R22'):
                if key in sp: scoped[key]=[sp[key][i] for i in indices]
            matrix = data.get('transmission_matrix_2x2') or {}
            coefficients = {k:[v[i] for i in indices] for k,v in matrix.get('spectra',{}).items()} or None
            metrics = extended_metrics(scoped, center_um=wl_c, coefficients=coefficients)
        except (OSError, KeyError, ValueError, IndexError, TypeError) as exc:
            return _failed(f"meep: không đọc được kết quả: {exc}", {"job_id": job.get("job_id")})
        return {"status": "ok", "metrics": metrics, "error": None,
                "meta": {"job_id": job.get("job_id"), "artifact_dir": str(path.parent),
                         "solver_version": data.get("solver_version"), "validation_scope": data.get("validation_scope","legacy_generic_2d"),
                         "technology":data.get("technology"), "local_artifacts": job.get("local_artifacts", []),
                         "warning": (data.get("solver_metadata") or {}).get("limitations")}}
