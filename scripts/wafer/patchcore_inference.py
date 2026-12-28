#!/usr/bin/env python
"""
Sliding-window PatchCore inference for wafer SEM images.

- Keeps the original SEM resolution.
- Extracts overlapping square windows (default 64x64, stride 16).
- Runs the existing PatchCoreEngine on each window.
- Aggregates local anomaly maps into a full-resolution heatmap.
- Thresholds the heatmap, extracts connected components, and merges nearby/
  overlapping boxes to reduce duplicate detections.
- Saves heatmap, overlay, binary mask, annotated boxes, crops, and JSON.

Run from repository root:
    python scripts/wafer/patchcore_sliding_inference.py `
        --image data/wafer_surface/test/example.jpg `
        --bank models/wafer/patchcore_memory.pt `
        --output outputs/wafer/patchcore_sliding `
        --patch-size 64 --stride 16

Important:
    --patch-size must match the image size used to build the memory bank.
    The percentile threshold is a candidate-region threshold, not a calibrated
    normal/defect decision threshold.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Iterable

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from PIL import Image, ImageDraw

from rag.wafer.models.patchcore_engine import PatchCoreEngine
from rag.wafer.preprocessing.images import image_tensor


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sliding-window PatchCore inference and merged-box visualization."
    )
    parser.add_argument("--image", required=True, help="Input SEM image.")
    parser.add_argument("--bank", default="models/wafer/patchcore_memory.pt")
    parser.add_argument("--output", default="outputs/wafer/patchcore_sliding")
    parser.add_argument("--patch-size", type=int, default=64,
                        help="Window size; must match PatchCore bank preprocessing.")
    parser.add_argument("--stride", type=int, default=16,
                        help="Sliding-window stride. Smaller values give denser coverage.")
    parser.add_argument("--threshold-percentile", type=float, default=97.0,
                        help="Global heatmap percentile used to create candidate mask.")
    parser.add_argument("--min-area", type=int, default=8,
                        help="Discard connected components smaller than this many pixels.")
    parser.add_argument("--merge-iou", type=float, default=0.10,
                        help="Merge boxes when IoU is at least this value.")
    parser.add_argument("--merge-gap", type=int, default=8,
                        help="Also merge boxes whose edges are within this many pixels.")
    parser.add_argument("--batch-size", type=int, default=16,
                        help="Number of windows per inference batch.")
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--max-windows", type=int, default=0,
                        help="Optional limit for quick tests; 0 means all windows.")
    return parser.parse_args()


def window_starts(length: int, patch: int, stride: int) -> list[int]:
    if length <= patch:
        return [0]
    starts = list(range(0, length - patch + 1, stride))
    last = length - patch
    if starts[-1] != last:
        starts.append(last)
    return starts


def extract_windows(image: Image.Image, patch: int, stride: int):
    """Yield (x, y, PIL patch); edge windows are padded when image is smaller."""
    width, height = image.size
    xs = window_starts(width, patch, stride)
    ys = window_starts(height, patch, stride)

    for y in ys:
        for x in xs:
            crop = image.crop((x, y, min(x + patch, width), min(y + patch, height)))
            if crop.size != (patch, patch):
                canvas = Image.new("RGB", (patch, patch))
                canvas.paste(crop, (0, 0))
                crop = canvas
            yield x, y, crop


def connected_components(binary: np.ndarray, min_area: int) -> list[dict]:
    """8-connected components, implemented without an OpenCV dependency."""
    h, w = binary.shape
    visited = np.zeros((h, w), dtype=np.uint8)
    components = []
    ys, xs = np.where(binary)

    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx]:
            continue

        stack = [(sy, sx)]
        visited[sy, sx] = 1
        min_x = max_x = sx
        min_y = max_y = sy
        area = 0

        while stack:
            cy, cx = stack.pop()
            area += 1
            min_x = min(min_x, cx)
            max_x = max(max_x, cx)
            min_y = min(min_y, cy)
            max_y = max(max_y, cy)

            for ny in range(max(0, cy - 1), min(h, cy + 2)):
                for nx in range(max(0, cx - 1), min(w, cx + 2)):
                    if binary[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = 1
                        stack.append((ny, nx))

        if area >= min_area:
            components.append({
                "x1": min_x, "y1": min_y,
                "x2": max_x + 1, "y2": max_y + 1,
                "area": area,
            })

    return components


def box_iou(a: dict, b: dict) -> float:
    ix1, iy1 = max(a["x1"], b["x1"]), max(a["y1"], b["y1"])
    ix2, iy2 = min(a["x2"], b["x2"]), min(a["y2"], b["y2"])
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    area_a = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"])
    area_b = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
    union = area_a + area_b - inter
    return inter / union if union else 0.0


def boxes_near(a: dict, b: dict, gap: int) -> bool:
    dx = max(0, max(a["x1"], b["x1"]) - min(a["x2"], b["x2"]))
    dy = max(0, max(a["y1"], b["y1"]) - min(a["y2"], b["y2"]))
    return dx <= gap and dy <= gap


def merge_boxes(boxes: list[dict], iou_threshold: float, gap: int) -> list[dict]:
    """
    Iteratively merge overlapping/nearby boxes.
    Merged geometry is the enclosing rectangle; area is summed only as metadata.
    """
    merged = [dict(b) for b in boxes]
    changed = True

    while changed:
        changed = False
        output = []
        while merged:
            current = merged.pop(0)
            index = 0
            while index < len(merged):
                other = merged[index]
                if box_iou(current, other) >= iou_threshold or boxes_near(current, other, gap):
                    current = {
                        "x1": min(current["x1"], other["x1"]),
                        "y1": min(current["y1"], other["y1"]),
                        "x2": max(current["x2"], other["x2"]),
                        "y2": max(current["y2"], other["y2"]),
                        "area": current.get("area", 0) + other.get("area", 0),
                    }
                    merged.pop(index)
                    changed = True
                    # Restart comparison because the expanded box may now overlap
                    # boxes that did not overlap the original box.
                    index = 0
                else:
                    index += 1
            output.append(current)
        merged = output

    return sorted(merged, key=lambda b: b.get("area", 0), reverse=True)


def main() -> None:
    args = parse_args()

    image_path = Path(args.image)
    bank_path = Path(args.bank)
    output_dir = Path(args.output)

    if not image_path.is_file():
        raise FileNotFoundError(f"Input image not found: {image_path}")
    if not bank_path.is_file():
        raise FileNotFoundError(f"Memory bank not found: {bank_path}")
    if args.patch_size <= 0 or args.stride <= 0:
        raise ValueError("--patch-size and --stride must be positive.")
    if args.stride > args.patch_size:
        raise ValueError("--stride should not exceed --patch-size; otherwise gaps appear.")
    if not 0 < args.threshold_percentile < 100:
        raise ValueError("--threshold-percentile must be between 0 and 100.")
    if args.min_area < 1 or args.batch_size < 1 or args.merge_gap < 0:
        raise ValueError("--min-area and --batch-size must be positive; --merge-gap nonnegative.")

    if args.device == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but unavailable.")
        device = torch.device("cuda")
    elif args.device == "cpu":
        device = torch.device("cpu")
    else:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    output_dir.mkdir(parents=True, exist_ok=True)
    crops_dir = output_dir / f"{image_path.stem}_crops"
    crops_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(image_path) as im:
        original = im.convert("RGB")
    width, height = original.size
    original_np = np.asarray(original)

    engine = PatchCoreEngine(str(bank_path), device=device)
    if engine.memory_bank is None:
        raise RuntimeError("PatchCore memory bank did not load.")

    # Sliding windows are generated in row-major order.
    windows = list(extract_windows(original, args.patch_size, args.stride))
    if args.max_windows > 0:
        windows = windows[:args.max_windows]

    heatmap_sum = np.zeros((height, width), dtype=np.float32)
    heatmap_count = np.zeros((height, width), dtype=np.uint16)
    window_scores = []
    print(f"Image size: {width}x{height}")
    print(f"Patch/stride: {args.patch_size}/{args.stride}")
    print(f"Windows: {len(windows)}")
    print(f"Device: {device}")
    print(f"Memory bank: {tuple(engine.memory_bank.shape)}")

    for start in range(0, len(windows), args.batch_size):
        group = windows[start:start + args.batch_size]
        # Infer each window separately because the current engine.predict()
        # returns heatmap[0]. This preserves one local map per sliding window.
        for x, y, patch in group:
            tensor = image_tensor(patch, args.patch_size)
            score, local_map = engine.predict(
                tensor,
                output_size=(args.patch_size, args.patch_size),
            )
            local = local_map.numpy().astype(np.float32)
            x2 = min(x + args.patch_size, width)
            y2 = min(y + args.patch_size, height)
            valid_w, valid_h = x2 - x, y2 - y

            heatmap_sum[y:y2, x:x2] += local[:valid_h, :valid_w]
            heatmap_count[y:y2, x:x2] += 1
            window_scores.append({
                "x": x, "y": y, "score": float(score)
            })

        if (start + len(group)) % max(args.batch_size * 10, 1) == 0 or start + len(group) == len(windows):
            print(f"Processed windows: {start + len(group)}/{len(windows)}")

    # Average overlapping local heatmaps. Pixels not covered (should not occur)
    # remain zero and are guarded against division by zero.
    full_heatmap = np.divide(
        heatmap_sum,
        np.maximum(heatmap_count, 1),
        dtype=np.float32,
    )

    if not np.isfinite(full_heatmap).all():
        raise RuntimeError("Aggregated heatmap contains NaN or infinite values.")

    threshold = float(np.percentile(full_heatmap, args.threshold_percentile))
    binary = full_heatmap >= threshold

    components = connected_components(binary, args.min_area)
    merged = merge_boxes(components, args.merge_iou, args.merge_gap)

    # Save visualizations.
    h_min, h_max = float(full_heatmap.min()), float(full_heatmap.max())
    if h_max > h_min:
        display_map = (full_heatmap - h_min) / (h_max - h_min)
    else:
        display_map = np.zeros_like(full_heatmap)

    stem = image_path.stem
    heatmap_path = output_dir / f"{stem}_sliding_heatmap.png"
    overlay_path = output_dir / f"{stem}_sliding_overlay.png"
    mask_path = output_dir / f"{stem}_sliding_mask.png"
    boxes_path = output_dir / f"{stem}_sliding_boxes.png"
    json_path = output_dir / f"{stem}_sliding_result.json"

    fig, axes = plt.subplots(1, 3, figsize=(18, 6))
    axes[0].imshow(original_np)
    axes[0].set_title("Original SEM")
    axes[0].axis("off")
    axes[1].imshow(display_map, cmap="inferno", vmin=0, vmax=1)
    axes[1].set_title("Sliding-window anomaly heatmap")
    axes[1].axis("off")
    axes[2].imshow(original_np)
    axes[2].imshow(display_map, cmap="inferno", alpha=0.45, vmin=0, vmax=1)
    axes[2].set_title("Heatmap overlay")
    axes[2].axis("off")
    fig.tight_layout()
    fig.savefig(overlay_path, dpi=180, bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 8))
    im = ax.imshow(display_map, cmap="inferno", vmin=0, vmax=1)
    ax.set_title("Aggregated PatchCore anomaly heatmap")
    ax.axis("off")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(heatmap_path, dpi=180, bbox_inches="tight")
    plt.close(fig)

    Image.fromarray((binary * 255).astype(np.uint8), mode="L").save(mask_path)

    # Draw final merged boxes and export corresponding crops.
    boxed = original.copy()
    draw = ImageDraw.Draw(boxed)
    final_boxes = []
    for index, box in enumerate(merged, start=1):
        x1, y1, x2, y2 = box["x1"], box["y1"], box["x2"], box["y2"]
        draw.rectangle((x1, y1, x2 - 1, y2 - 1), outline=(255, 40, 40), width=2)
        draw.text((x1 + 2, max(0, y1 - 14)), f"R{index}", fill=(255, 40, 40))
        crop_path = crops_dir / f"{stem}_region_{index:03d}.png"
        original.crop((x1, y1, x2, y2)).save(crop_path)
        final_boxes.append({
            **box,
            "width": x2 - x1,
            "height": y2 - y1,
            "crop": str(crop_path),
        })
    boxed.save(boxes_path)

    result = {
        "image": str(image_path),
        "memory_bank": str(bank_path),
        "device": str(device),
        "original_size": [width, height],
        "patch_size": args.patch_size,
        "stride": args.stride,
        "windows_processed": len(windows),
        "window_score_max": max((x["score"] for x in window_scores), default=0.0),
        "heatmap_min": h_min,
        "heatmap_max": h_max,
        "threshold_percentile": args.threshold_percentile,
        "threshold_value": threshold,
        "candidate_pixel_ratio": float(binary.mean()),
        "connected_components_before_merge": len(components),
        "boxes_after_merge": final_boxes,
        "merge": {
            "iou_threshold": args.merge_iou,
            "edge_gap_pixels": args.merge_gap,
        },
        "outputs": {
            "heatmap": str(heatmap_path),
            "overlay": str(overlay_path),
            "mask": str(mask_path),
            "boxes": str(boxes_path),
            "crops_dir": str(crops_dir),
        },
        "note": (
            "Boxes are merged when they overlap enough or their edges are within "
            "merge-gap pixels. Percentile threshold is for candidate localization, "
            "not a calibrated normal/defect decision threshold."
        ),
    }
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n========== SLIDING PATCHCORE ==========")
    print(f"Windows processed: {len(windows)}")
    print(f"Max window anomaly score: {result['window_score_max']:.6f}")
    print(f"Heatmap range: [{h_min:.6f}, {h_max:.6f}]")
    print(f"Threshold: {threshold:.6f} (p{args.threshold_percentile:g})")
    print(f"Components before merge: {len(components)}")
    print(f"Boxes after merge: {len(final_boxes)}")
    print(f"Overlay: {overlay_path}")
    print(f"Boxes: {boxes_path}")
    print(f"Crops: {crops_dir}")
    print(f"Metadata: {json_path}")
    if device.type == "cuda":
        print(f"Peak GPU memory: {torch.cuda.max_memory_allocated(device) / 1024**3:.2f} GB")
    print("=======================================")


if __name__ == "__main__":
    main()
