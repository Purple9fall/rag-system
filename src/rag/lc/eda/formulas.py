"""Công thức self-imaging chuẩn của MMI, dùng để ước lượng điểm xuất phát.

Đây là ước lượng giải tích. Mọi con số cuối cùng phải được kiểm chứng bằng mô phỏng.
"""
from __future__ import annotations

import math

# Hệ số chiều dài theo kiểu giao thoa: L = (p/N) * factor * Lpi
INTERFERENCE_FACTORS = {"general": 3.0, "paired": 1.0}
# Vị trí cổng 2x2 so với trục giữa, theo tỉ lệ We: general = We/4, paired = We/6
PORT_OFFSET_RATIO = {"general": 1 / 4, "paired": 1 / 6}


def _positive(**values: float) -> None:
    for name, value in values.items():
        if not value > 0:
            raise ValueError(f"{name} phải > 0 (nhận {value})")


def effective_width_um(
    width_um: float,
    core_index: float,
    cladding_index: float | None = None,
    wavelength_um: float = 1.55,
    sigma: int = 0,
) -> float:
    """We = W + (λ/π)(nc/nr)^(2σ)(nr²-nc²)^(-1/2); σ=0 cho TE.

    Không có cladding_index thì trả về W (bỏ qua độ thấm trường vào lớp bọc).
    """
    _positive(width_um=width_um, core_index=core_index, wavelength_um=wavelength_um)
    if cladding_index is None or not 0 < cladding_index < core_index:
        return width_um
    ratio = (cladding_index / core_index) ** (2 * sigma)
    return width_um + (wavelength_um / math.pi) * ratio * (core_index**2 - cladding_index**2) ** -0.5


def beat_length_um(effective_width: float, core_index: float, wavelength_um: float) -> float:
    """Lπ ≈ 4·nr·We² / (3·λ0)."""
    _positive(effective_width=effective_width, core_index=core_index, wavelength_um=wavelength_um)
    return 4 * core_index * effective_width**2 / (3 * wavelength_um)


def mmi_length_um(beat_length: float, n_images: int = 2, interference: str = "paired", p: int = 1) -> float:
    if interference not in INTERFERENCE_FACTORS:
        raise ValueError(f"interference phải là {sorted(INTERFERENCE_FACTORS)}")
    if n_images < 1 or p < 1:
        raise ValueError("n_images và p phải >= 1")
    return (p / n_images) * INTERFERENCE_FACTORS[interference] * beat_length


def estimate_mmi(
    width_um: float,
    core_index: float,
    wavelength_um: float = 1.55,
    cladding_index: float | None = None,
    n_images: int = 2,
    interference: str = "paired",
) -> dict:
    """Điểm xuất phát cho MMI 2x2 (n_images=2). Kết quả là ước lượng, chưa phải thiết kế."""
    we = effective_width_um(width_um, core_index, cladding_index, wavelength_um)
    lpi = beat_length_um(we, core_index, wavelength_um)
    offset = we * PORT_OFFSET_RATIO[interference]
    return {
        "effective_width_um": round(we, 4),
        "beat_length_um": round(lpi, 4),
        "mmi_length_um": round(mmi_length_um(lpi, n_images, interference), 4),
        "port_offset_um": round(offset, 4),
        "interference": interference,
        "n_images": n_images,
        "note": "Ước lượng giải tích (self-imaging); cần mô phỏng để kiểm chứng.",
    }
