"""Chọn điểm thiết kế tiếp theo một cách tất định (không dùng LLM).

Tìm kiếm cục bộ ngẫu nhiên có seed quanh điểm tốt nhất, bước thu nhỏ dần. Đây là bản tối
giản để vòng lặp chạy được; thay bằng Bayesian optimization (scikit-optimize, BoTorch...)
khi mỗi lần mô phỏng thật đã tốn nhiều thời gian.
"""
from __future__ import annotations

import random

FREE_VARS = ("mmi_length_um", "input_offset_um")


def clip_to_bounds(params: dict, bounds: dict) -> dict:
    out = dict(params)
    for key, (lo, hi) in bounds.items():
        if key in out:
            out[key] = min(max(out[key], lo), hi)
    return out


def propose_next(
    history: list[dict],
    start: dict,
    bounds: dict,
    iteration: int,
    *,
    seed: int = 0,
    free_vars: tuple[str, ...] = FREE_VARS,
    tie_offsets: bool = True,
    step_fraction: float = 0.15,
    shrink: float = 0.8,
) -> dict:
    ok = [h for h in history if h.get("status") == "ok" and h.get("objective") is not None]
    if iteration == 0 and not ok:
        return dict(start)
    base = min(ok, key=lambda h: h["objective"])["params"] if ok else start
    rng = random.Random(f"{seed}-{iteration}")
    new = dict(base)
    for var in free_vars:
        lo, hi = bounds[var]
        step = (hi - lo) * step_fraction * (shrink ** iteration)
        new[var] = base[var] + rng.gauss(0.0, step)
    new = clip_to_bounds({k: (round(v, 4) if k in free_vars else v) for k, v in new.items()}, bounds)
    if tie_offsets and "input_offset_um" in free_vars:
        new["output_offset_um"] = new["input_offset_um"]
    return new
