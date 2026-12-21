"""Ràng buộc chế tạo. Giá trị mặc định là PLACEHOLDER, hãy thay bằng design rule của PDK thật."""
from __future__ import annotations

from dataclasses import dataclass

from .parameters import MMIParameters


@dataclass
class FabConstraints:
    min_wg_width_um: float = 0.2
    min_port_gap_um: float = 0.2
    max_mmi_length_um: float = 500.0
    max_mmi_width_um: float = 20.0


def check_candidate(params: dict, c: FabConstraints) -> list[str]:
    """Trả về danh sách vi phạm (rỗng = hợp lệ). Không tự sửa tham số."""
    v: list[str] = []
    try:
        MMIParameters.model_validate(params)
    except ValueError as exc:
        return [str(exc)]
    wg = params["wg_width_nm"] / 1000.0
    width, length = params["mmi_width_um"], params["mmi_length_um"]
    if wg < c.min_wg_width_um:
        v.append(f"độ rộng waveguide {wg:.3f} µm < tối thiểu {c.min_wg_width_um} µm")
    if length <= 0 or length > c.max_mmi_length_um:
        v.append(f"chiều dài MMI {length:.2f} µm ngoài khoảng (0, {c.max_mmi_length_um}] µm")
    if width <= 0 or width > c.max_mmi_width_um:
        v.append(f"độ rộng MMI {width:.2f} µm ngoài khoảng (0, {c.max_mmi_width_um}] µm")
    for key in ("input_offset_um", "output_offset_um"):
        off = params[key]
        if off <= 0:
            v.append(f"{key} phải > 0")
            continue
        if off + wg / 2 > width / 2:
            v.append(f"{key}={off:.3f} µm làm cổng vượt ra ngoài vùng MMI")
        gap = 2 * off - wg
        if gap < c.min_port_gap_um:
            v.append(f"khe giữa hai cổng ({key}) {gap:.3f} µm < tối thiểu {c.min_port_gap_um} µm")
    return v
