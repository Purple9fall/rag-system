"""Tính metric MMI từ phổ truyền qua (không phụ thuộc solver)."""
from __future__ import annotations

import math

FLOOR = 1e-12


def _db_loss(t: float) -> float:
    return -10.0 * math.log10(max(t, FLOOR))


def metrics_from_spectra(
    wavelengths_um: list[float],
    t_bar: list[float],
    t_cross: list[float],
    *,
    center_um: float | None = None,
) -> dict:
    """Excess loss = -10log10(T_bar+T_cross); imbalance = |10log10(T_bar/T_cross)|.

    Đây là cùng định nghĩa với các câu hỏi Q038/Q039 của pic_bench.
    """
    n = len(wavelengths_um)
    if n == 0 or len(t_bar) != n or len(t_cross) != n:
        raise ValueError("wavelengths, t_bar, t_cross phải cùng độ dài và không rỗng")
    excess = [_db_loss(b + c) for b, c in zip(t_bar, t_cross)]
    imbalance = [abs(10.0 * math.log10(max(b, FLOOR) / max(c, FLOOR))) for b, c in zip(t_bar, t_cross)]
    target = center_um if center_um is not None else (wavelengths_um[0] + wavelengths_um[-1]) / 2
    i = min(range(n), key=lambda k: abs(wavelengths_um[k] - target))
    return {
        "center_wavelength_um": round(wavelengths_um[i], 5),
        "excess_loss_db": round(excess[i], 4),
        "imbalance_db": round(imbalance[i], 4),
        "bar_transmission": round(t_bar[i], 5),
        "cross_transmission": round(t_cross[i], 5),
        "total_transmission": round(t_bar[i] + t_cross[i], 5),
        "excess_loss_db_worst": round(max(excess), 4),
        "imbalance_db_worst": round(max(imbalance), 4),
        "num_wavelengths": n,
        "spectrum": {
            "wavelengths_um": list(wavelengths_um),
            "excess_loss_db": excess,
            "imbalance_db": imbalance,
        },
    }


def bandwidth_nm(
    wavelengths_um: list[float],
    excess_loss_db: list[float],
    imbalance_db: list[float],
    max_excess_loss_db: float,
    max_imbalance_db: float,
) -> float:
    """Độ rộng (nm) của dải bước sóng liên tục dài nhất mà cả hai chỉ tiêu đạt ngưỡng.

    Một điểm đơn lẻ cho 0 nm: cần quét đủ dày để con số này có ý nghĩa.
    """
    best = 0.0
    start = None
    last = None
    for wl, el, im in zip(wavelengths_um, excess_loss_db, imbalance_db):
        if el <= max_excess_loss_db and im <= max_imbalance_db:
            start = wl if start is None else start
            last = wl
            best = max(best, (last - start) * 1000.0)
        else:
            start = last = None
    return round(best, 3)
