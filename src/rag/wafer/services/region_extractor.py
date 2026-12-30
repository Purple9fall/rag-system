
import cv2
import numpy as np


def extract_regions(
    heatmap,
    threshold: float,
    min_area: int,
    max_area_ratio: float = 0.25,
    min_peak_score: float = 0.55,
    min_mean_score: float = 0.0,
):
    """
    Extract defect candidates from PatchCore anomaly heatmap.

    Args:
        heatmap: 2D anomaly heatmap.
        threshold: Initial anomaly threshold.
        min_area: Minimum connected-component area.
        max_area_ratio: Maximum allowed bbox area / image area.
        min_peak_score: Minimum peak anomaly score.
        min_mean_score: Minimum mean anomaly score.

    Returns:
        List of defect regions sorted by anomaly score.
    """
    heat = np.asarray(heatmap, dtype=np.float32)

    if heat.ndim != 2:
        raise ValueError("Heatmap must be a 2D array")

    if heat.size == 0:
        return []

    if not np.isfinite(heat).all():
        heat = np.nan_to_num(heat, nan=0.0, posinf=1.0, neginf=0.0)

    height, width = heat.shape
    image_area = height * width

    # Initial threshold mask
    mask = (heat >= threshold).astype(np.uint8)

    # Remove isolated noise without aggressively connecting regions
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_OPEN,
        kernel,
    )

    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        mask,
        connectivity=8,
    )

    regions = []

    for label in range(1, count):
        x, y, w, h, area = stats[label]

        if int(area) < min_area:
            continue

        bbox_area = int(w) * int(h)
        area_ratio = bbox_area / image_area

        # Reject components covering too much of the wafer
        if area_ratio > max_area_ratio:
            print(f"[Wafer] Bỏ vùng quá lớn: box chiếm {area_ratio:.0%} ảnh "
                  f"(giới hạn {max_area_ratio:.0%})")
            continue

        component_mask = labels == label
        component_scores = heat[component_mask]

        peak_score = float(component_scores.max())
        mean_score = float(component_scores.mean())

        if peak_score < min_peak_score:
            continue

        if mean_score < min_mean_score:
            continue

        regions.append({
            "bbox": [
                int(x),
                int(y),
                int(x + w),
                int(y + h),
            ],
            "anomaly_score": peak_score,
            "mean_anomaly_score": mean_score,
            "area": int(area),
            "area_ratio": float(area_ratio),
        })

    return sorted(
        regions,
        key=lambda r: r["anomaly_score"],
        reverse=True,
    )
