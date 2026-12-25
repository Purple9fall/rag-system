"""Bayesian optimization cho MMI 2x2 (ghép cặp) trên solver Meep từ xa.

    python scripts/optimize_mmi_2x2.py --suggest-only      # chỉ in input tiếp theo
    python scripts/optimize_mmi_2x2.py --iterations 20     # chạy vòng kín
"""
from __future__ import annotations

import argparse
import cmath
import json
import math
import warnings
from pathlib import Path

import numpy as np
from scipy.stats import norm, qmc
from sklearn.exceptions import ConvergenceWarning
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

# Tham số giữ cố định (khớp lần chạy gốc)
FIXED = dict(wg_width_nm=500.0, port_length_um=3.5, core_index=2.85,
             cladding_index=1.444, resolution=20, pml_um=1.0)
BAND = (1.53, 1.57)          # dải tối ưu, um
NUM_WAVELENGTHS = 5
WAVELENGTH0 = 1.55

# Biến tối ưu: alpha = L / (L_pi/2), W, beta = offset / (We/6)
NAMES = ("alpha", "mmi_width_um", "beta")
BOUNDS = np.array([[0.85, 1.10], [3.8, 4.4], [0.93, 1.07]])

# Trọng số hàm mục tiêu (dB, dB, độ)
W_LOSS, W_IMBALANCE, W_PHASE = 1.0, 1.0, 0.05


def effective_width(width_um: float) -> float:
    n, nc = FIXED["core_index"], FIXED["cladding_index"]
    return width_um + WAVELENGTH0 / (math.pi * math.sqrt(n * n - nc * nc))


def half_beat_length(width_um: float) -> float:
    """L_pi/2: chiều dài 3 dB lý thuyết của giao thoa ghép cặp."""
    we = effective_width(width_um)
    n0 = math.sqrt(FIXED["core_index"] ** 2 - (WAVELENGTH0 / (2 * we)) ** 2)
    return 2 * n0 * we**2 / (3 * WAVELENGTH0)


def to_params(x) -> dict:
    alpha, width, beta = (float(v) for v in x)
    offset = beta * effective_width(width) / 6
    return dict(mmi_length_um=round(alpha * half_beat_length(width), 3),
                mmi_width_um=round(width, 3),
                input_offset_um=round(offset, 3),
                output_offset_um=round(offset, 3))


def to_x(p: dict) -> np.ndarray:
    width = p["mmi_width_um"]
    return np.array([p["mmi_length_um"] / half_beat_length(width), width,
                     p["input_offset_um"] / (effective_width(width) / 6)])


def metrics(result: dict) -> dict:
    """Cost (càng nhỏ càng tốt) từ công suất mode cơ bản trong dải BAND."""
    spectra = result["transmission_matrix_2x2"]["spectra"]
    rows = []
    for i, wl in enumerate(result["wavelengths_um"]):
        if not BAND[0] <= wl <= BAND[1]:
            continue
        for bar_key, cross_key in (("S31", "S41"), ("S42", "S32")):
            bar = complex(spectra[bar_key][i]["real"], spectra[bar_key][i]["imag"])
            cross = complex(spectra[cross_key][i]["real"], spectra[cross_key][i]["imag"])
            p_bar, p_cross = max(abs(bar) ** 2, 1e-9), max(abs(cross) ** 2, 1e-9)
            phase = math.degrees(cmath.phase(cross * bar.conjugate()))
            rows.append((-10 * math.log10(p_bar + p_cross),
                         abs(10 * math.log10(p_bar / p_cross)),
                         abs(phase - 90) if phase > -90 else abs(phase + 270)))
    if not rows:
        raise ValueError("Không có bước sóng nào nằm trong BAND")
    loss, imbalance, phase_err = np.mean(rows, axis=0)
    cost = W_LOSS * loss + W_IMBALANCE * imbalance + W_PHASE * phase_err
    return dict(cost=float(cost), excess_loss_db=float(loss),
                imbalance_db=float(imbalance), phase_error_deg=float(phase_err))


def comparable(p: dict) -> bool:
    """Chỉ dùng lại kết quả cũ nếu cùng điều kiện mô phỏng."""
    return (p.get("compute_transmission_matrix", False)
            and all(math.isclose(p.get(k, math.nan), v) for k, v in FIXED.items())
            and p.get("input_offset_um") == p.get("output_offset_um"))


def load_observations(history: Path, seed_dir: Path) -> list[dict]:
    found = {}
    for path in sorted(seed_dir.glob("*/mmi_2x2_results.json")):
        result = json.loads(path.read_text(encoding="utf-8"))
        if comparable(result["parameters"]):
            params = {k: result["parameters"][k] for k in to_params(BOUNDS[:, 0])}
            found[tuple(params.values())] = {"params": params, **metrics(result)}
            print(f"[seed] nạp   {path.parent.name}")
        else:
            print(f"[seed] bỏ qua {path.parent.name} (khác điều kiện mô phỏng)")
    if history.exists():
        for line in history.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                found[tuple(row["params"].values())] = row
    return list(found.values())


def suggest(observations: list[dict], n_init: int = 8, seed: int = 0) -> dict:
    """Đề xuất input tiếp theo: khởi tạo Sobol, sau đó GP + Expected Improvement."""
    rng = np.random.default_rng(seed + len(observations))
    low, high = BOUNDS[:, 0], BOUNDS[:, 1]
    tried = {tuple(o["params"].values()) for o in observations}
    warm = to_params([0.985, 4.0, 1.0])
    if tuple(warm.values()) not in tried:
        return warm
    if len(observations) < n_init:
        sobol = qmc.Sobol(d=len(NAMES), seed=seed).random_base2(6)
        for unit in sobol:
            params = to_params(low + unit * (high - low))
            if tuple(params.values()) not in tried:
                return params

    x = np.array([(to_x(o["params"]) - low) / (high - low) for o in observations])
    y = np.array([o["cost"] for o in observations])
    kernel = (ConstantKernel(1.0) * Matern([0.3] * len(NAMES), (0.05, 3.0), nu=2.5)
              + WhiteKernel(1e-4, (1e-8, 1e-1)))
    gp = GaussianProcessRegressor(kernel=kernel, normalize_y=True,
                                  n_restarts_optimizer=5, random_state=seed)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        gp.fit(x, y)

    best = x[np.argmin(y)]
    candidates = np.vstack([
        rng.random((8000, len(NAMES))),
        np.clip(best + rng.normal(0, 0.05, (2000, len(NAMES))), 0, 1),
    ])
    mean, std = gp.predict(candidates, return_std=True)
    std = np.maximum(std, 1e-9)
    gain = y.min() - mean - 0.01
    ei = gain * norm.cdf(gain / std) + std * norm.pdf(gain / std)
    for index in np.argsort(ei)[::-1]:
        params = to_params(low + candidates[index] * (high - low))
        if tuple(params.values()) not in tried:
            return params
    raise RuntimeError("Không còn điểm mới để thử")


def evaluate(params: dict) -> dict:
    """Gọi solver Meep từ xa và tính cost."""
    from rag.integrations.meep_tools import run_meep_mmi_2x2

    job = run_meep_mmi_2x2(**params, **FIXED, wavelength_min_um=BAND[0],
                           wavelength_max_um=BAND[1],
                           num_wavelengths=NUM_WAVELENGTHS,
                           compute_transmission_matrix=True)
    if job.get("status") != "succeeded":
        raise RuntimeError(f"Job {job.get('status')}: {job.get('error')}")
    path = next((p for p in job.get("local_artifacts", [])
                 if Path(p).name == "mmi_2x2_results.json"), None)
    if path is None:
        raise RuntimeError("Không tìm thấy mmi_2x2_results.json trong artifacts")
    result = json.loads(Path(path).read_text(encoding="utf-8"))
    return {"params": params, "job_id": job.get("job_id"), **metrics(result)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Bayesian optimization cho MMI 2x2")
    parser.add_argument("--iterations", type=int, default=20)
    parser.add_argument("--suggest-only", action="store_true")
    parser.add_argument("--seed-dir", type=Path, default=Path("data/processed/simulations"))
    parser.add_argument("--history", type=Path,
                        default=Path("data/processed/optimization/mmi_2x2.jsonl"))
    args = parser.parse_args()

    observations = load_observations(args.history, args.seed_dir)
    if args.suggest_only:
        print(json.dumps({**suggest(observations), **FIXED}, indent=2))
        return
    args.history.parent.mkdir(parents=True, exist_ok=True)
    for step in range(1, args.iterations + 1):
        row = evaluate(suggest(observations))
        observations.append(row)
        with args.history.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
        print(f"[{step}/{args.iterations}] cost={row['cost']:.3f} "
              f"EL={row['excess_loss_db']:.2f} dB IB={row['imbalance_db']:.2f} dB "
              f"phase_err={row['phase_error_deg']:.1f} deg {row['params']}")
    best = min(observations, key=lambda o: o["cost"])
    print("\nTốt nhất:", json.dumps(best, indent=2))


if __name__ == "__main__":
    main()
