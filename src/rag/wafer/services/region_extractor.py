import cv2
import numpy as np

def extract_regions(heatmap, threshold: float, min_area: int):
    heat = np.asarray(heatmap, dtype=np.float32)
    # Threshold the heatmap; connected components provide candidate regions.
    mask = (heat >= threshold).astype(np.uint8)
    kernel = np.ones((3, 3), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    regions = []
    for label in range(1, count):
        x, y, w, h, area = stats[label]
        if int(area) < min_area:
            continue
        region_score = float(heat[labels == label].max())
        regions.append({"bbox": [int(x), int(y), int(x+w), int(y+h)],
                        "anomaly_score": region_score})
    return sorted(regions, key=lambda r: r["anomaly_score"], reverse=True)
