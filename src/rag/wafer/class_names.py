"""Tên lỗi cho các nhãn 1..5 của ResNet50 (Carinthia-S)."""

DEFECT_NAMES = {
    "1": "Vết xước / vệt dài mờ (Streaks)",
    "2": "Đường thẳng mảnh (Lines)",
    "3": "Hạt bụi / dị vật (Particles)",
    "4": "Lỗ rỗ / hố lõm (Pits)",
    "5": "Đốm tròn phẳng (Round flat spots)",
}

UNKNOWN_DEFECT = "Chưa xác định"
NO_DEFECT_MESSAGE = "Không có lỗi."


def defect_name(label: str) -> str:
    return DEFECT_NAMES.get(label, UNKNOWN_DEFECT)
