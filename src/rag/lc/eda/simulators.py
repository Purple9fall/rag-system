"""Simulator cho vòng kín: một giao diện, hai backend.

Giao diện: `simulate(params) -> {"status": "ok"|"failed", "metrics": dict|None,
"meta": dict, "error": str|None}`.

params gồm: mmi_length_um, mmi_width_um, wg_width_nm, input_offset_um, output_offset_um,
wavelength_min_um, wavelength_max_um, num_wavelengths, core_index, cladding_index, resolution.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Protocol

from .formulas import estimate_mmi
from .metrics import metrics_from_spectra


class Simulator(Protocol):
    name: str

    def simulate(self, params: dict) -> dict: ...


def _linspace(a: float, b: float, n: int) -> list[float]:
    if n <= 1:
        return [a]
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def _failed(message: str, meta: dict | None = None) -> dict:
    return {"status": "failed", "metrics": None, "meta": meta or {}, "error": message}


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
            metrics = metrics_from_spectra(wls, t_bar, t_cross, center_um=wl_c)
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            return _failed(f"synthetic: tham số không hợp lệ: {exc}")
        return {"status": "ok", "metrics": metrics, "error": None,
                "meta": {"synthetic": True,
                         "warning": "Kết quả TỔNG HỢP để thử vòng lặp, không phải mô phỏng vật lý."}}


class MeepMMI2x2Simulator:
    """Gọi workflow `meep_mmi_2x2` trên máy Windows (qua rag.integrations.meep_tools).

    Đọc phổ T31/T41 (kích cổng vào 1) từ artifact `mmi_2x2_results.json` đã tải về.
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
            job = self._run(
                mmi_length_um=params["mmi_length_um"],
                mmi_width_um=params["mmi_width_um"],
                wg_width_nm=params["wg_width_nm"],
                input_offset_um=params["input_offset_um"],
                output_offset_um=params["output_offset_um"],
                wavelength_min_um=params["wavelength_min_um"],
                wavelength_max_um=params["wavelength_max_um"],
                num_wavelengths=int(params.get("num_wavelengths", 7)),
                core_index=params["core_index"],
                cladding_index=params["cladding_index"],
                resolution=int(params.get("resolution", 20)),
                compute_transmission_matrix=False,
                download_artifacts=True,
            )
        except Exception as exc:  # noqa: BLE001 - mọi lỗi mạng/solver đều quy về 'failed'
            return _failed(f"meep: {type(exc).__name__}: {exc}")
        if job.get("status") != "succeeded":
            return _failed(f"meep: job {job.get('status')}: {job.get('error') or job.get('warnings')}",
                           {"job_id": job.get("job_id")})
        path = next((Path(p) for p in job.get("local_artifacts", []) if Path(p).name == self.ARTIFACT), None)
        if path is None or not path.is_file():
            return _failed(f"meep: không thấy artifact {self.ARTIFACT}", {"job_id": job.get("job_id")})
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            sp = data["spectra"]
            wl_c = (params["wavelength_min_um"] + params["wavelength_max_um"]) / 2
            metrics = metrics_from_spectra(sp["wavelengths_um"], sp["T31"], sp["T41"], center_um=wl_c)
        except (OSError, KeyError, ValueError) as exc:
            return _failed(f"meep: không đọc được kết quả: {exc}", {"job_id": job.get("job_id")})
        return {"status": "ok", "metrics": metrics, "error": None,
                "meta": {"job_id": job.get("job_id"), "artifact_dir": str(path.parent),
                         "solver_version": data.get("solver_version"),
                         "warning": (data.get("solver_metadata") or {}).get("limitations")}}
