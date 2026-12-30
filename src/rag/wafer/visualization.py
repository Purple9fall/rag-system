"""Vẽ heatmap bất thường và bounding box lên ảnh wafer."""
import base64

import cv2
import numpy as np
from PIL import Image

MIN_SIDE = 640
MAX_SIDE = 1600
HEATMAP_ALPHA = 0.45


def render_overlay(image: Image.Image, heatmap: np.ndarray, regions: list[dict]) -> str:
    """Trả về ảnh PNG (base64) gồm ảnh gốc, heatmap và các box đánh số theo region_id."""
    rgb = np.asarray(image.convert("RGB"))
    height, width = rgb.shape[:2]

    # Phóng ảnh nhỏ cho dễ đọc, thu ảnh lớn để giới hạn dung lượng.
    longest = max(height, width)
    scale = min(max(longest, MIN_SIDE), MAX_SIDE) / longest
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    canvas = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), size)

    # Thang màu cố định từ 0, để ảnh bình thường không bị tô đỏ giả.
    heat = np.nan_to_num(np.asarray(heatmap, dtype=np.float32))
    heat = cv2.resize(heat, size) / max(1.0, float(heat.max()))
    colored = cv2.applyColorMap((np.clip(heat, 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_JET)
    canvas = cv2.addWeighted(colored, HEATMAP_ALPHA, canvas, 1 - HEATMAP_ALPHA, 0)

    for region in regions:
        x1, y1, x2, y2 = (round(v * scale) for v in region["bbox"])
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (255, 255, 255), 2)
        # cv2 không vẽ được tiếng Việt: chỉ ghi số vùng, tên lỗi nằm trong bảng.
        origin = (x1 + 2, y1 - 6 if y1 > 22 else y1 + 20)
        for color, thickness in (((0, 0, 0), 4), ((255, 255, 255), 2)):
            cv2.putText(canvas, f"#{region['region_id']}", origin,
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, thickness, cv2.LINE_AA)

    ok, buffer = cv2.imencode(".png", canvas)
    if not ok:
        raise RuntimeError("Không mã hoá được ảnh overlay")
    return base64.b64encode(buffer.tobytes()).decode("ascii")
