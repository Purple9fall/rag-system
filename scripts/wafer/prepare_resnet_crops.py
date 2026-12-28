#!/usr/bin/env python
"""Create defect crops from Carinthia-S image/mask CSV splits.

Expected CSV columns:
image_path, mask_path, filename, label, image_abs, mask_abs

Masks are treated as binary foreground masks (mask pixel > mask_threshold).
The script writes crops separately for train/val/test and a manifest.csv.
It never re-splits images.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage


def resolve_path(value: str, abs_value: str, raw_root: Path, kind: str) -> Path:
    # Prefer the absolute column only if it exists on this machine.
    if abs_value:
        p = Path(abs_value)
        if p.exists():
            return p
    rel = Path(value)
    candidates = [
        raw_root / rel,
        raw_root.parent / rel,
        raw_root / kind / rel.name,
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"Cannot find {kind}: abs={abs_value!r}, relative={value!r}. "
        f"Checked: {[str(x) for x in candidates]}"
    )


def component_boxes(mask: np.ndarray, threshold: int, min_area: int):
    binary = mask > threshold
    labels, n = ndimage.label(binary)
    objects = ndimage.find_objects(labels)
    boxes = []
    for idx, slc in enumerate(objects, start=1):
        if slc is None:
            continue
        y0, y1 = slc[0].start, slc[0].stop
        x0, x1 = slc[1].start, slc[1].stop
        area = int((labels[slc] == idx).sum())
        if area >= min_area:
            boxes.append((x0, y0, x1, y1, area))
    return boxes, int(binary.sum()), int(n)


def expand_box(box, image_w, image_h, padding, square):
    x0, y0, x1, y1, _ = box
    bw, bh = x1 - x0, y1 - y0
    px, py = int(round(bw * padding)), int(round(bh * padding))
    x0, y0 = max(0, x0 - px), max(0, y0 - py)
    x1, y1 = min(image_w, x1 + px), min(image_h, y1 + py)

    if square:
        side = max(x1 - x0, y1 - y0)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        nx0, ny0 = int(round(cx - side / 2)), int(round(cy - side / 2))
        nx1, ny1 = nx0 + side, ny0 + side
        if nx0 < 0:
            nx1 -= nx0
            nx0 = 0
        if ny0 < 0:
            ny1 -= ny0
            ny0 = 0
        if nx1 > image_w:
            nx0 -= nx1 - image_w
            nx1 = image_w
        if ny1 > image_h:
            ny0 -= ny1 - image_h
            ny1 = image_h
        x0, y0 = max(0, nx0), max(0, ny0)
        x1, y1 = min(image_w, nx1), min(image_h, ny1)
    return x0, y0, x1, y1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits-dir", default="data/wafer_surface/carinthia-s/splits")
    ap.add_argument("--raw-root", default="data/wafer_surface/carinthia-s/raw")
    ap.add_argument("--output", default="data/wafer_classifier")
    ap.add_argument("--mask-threshold", type=int, default=0,
                    help="Foreground is mask pixel > this value. Inspect masks before relying on default.")
    ap.add_argument("--min-area", type=int, default=8,
                    help="Discard connected components smaller than this many mask pixels.")
    ap.add_argument("--padding", type=float, default=0.35,
                    help="Padding as a fraction of each component box width/height.")
    ap.add_argument("--no-square", action="store_true",
                    help="Do not expand crop boxes to square.")
    ap.add_argument("--save-mask-crops", action="store_true")
    args = ap.parse_args()

    splits_dir, raw_root, out_root = map(Path, (args.splits_dir, args.raw_root, args.output))
    split_csvs = {
        "train": splits_dir / "classifier_train.csv",
        "val": splits_dir / "classifier_val.csv",
        "test": splits_dir / "classifier_test.csv",
    }
    for split, csv_path in split_csvs.items():
        if not csv_path.exists():
            raise FileNotFoundError(csv_path)

    manifest = []
    report = {"splits": {}, "mask_threshold": args.mask_threshold,
              "min_area": args.min_area, "padding": args.padding}
    for split, csv_path in split_csvs.items():
        split_report = {"images": 0, "crops": 0, "skipped_class_6": 0,
                        "skipped_no_components": 0, "errors": [], "class_crops": {}}
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        for row_num, row in enumerate(rows, start=2):
            split_report["images"] += 1
            try:
                image_path = resolve_path(row.get("image_path", ""), row.get("image_abs", ""),
                                           raw_root, "images")
                mask_path = resolve_path(row.get("mask_path", ""), row.get("mask_abs", ""),
                                         raw_root, "masks")
                label = int(row["label"])
                if label not in range(1, 7):
                    raise ValueError(f"Expected label 1..6, got {label}")

                # Class 6 is normal (no anomaly), so exclude it from defect crops.
                if label == 6:
                    split_report["skipped_class_6"] += 1
                    continue

                image = Image.open(image_path).convert("RGB")
                mask_img = Image.open(mask_path)
                # If mask has multiple channels, use first channel; preserve integer mask values.
                mask_arr = np.asarray(mask_img)
                if mask_arr.ndim == 3:
                    mask_arr = mask_arr[..., 0]
                if mask_arr.shape != (image.height, image.width):
                    mask_img = mask_img.resize(image.size, Image.Resampling.NEAREST)
                    mask_arr = np.asarray(mask_img)
                    if mask_arr.ndim == 3:
                        mask_arr = mask_arr[..., 0]

                boxes, foreground_pixels, component_count = component_boxes(
                    mask_arr, args.mask_threshold, args.min_area
                )
                if not boxes:
                    split_report["skipped_no_components"] += 1
                    split_report["errors"].append({
                        "row": row_num, "filename": row.get("filename", ""),
                        "reason": "No foreground components; inspect mask polarity/threshold."
                    })
                    continue

                stem = row.get("filename") or Path(image_path).stem
                for component_idx, box in enumerate(boxes, start=1):
                    x0, y0, x1, y1 = expand_box(
                        box, image.width, image.height, args.padding, not args.no_square
                    )
                    if x1 <= x0 or y1 <= y0:
                        continue
                    crop = image.crop((x0, y0, x1, y1))
                    crop_name = f"{stem}_c{component_idx:03d}.jpg"
                    rel_crop = Path(split) / f"class_{label}" / crop_name
                    crop_path = out_root / rel_crop
                    crop_path.parent.mkdir(parents=True, exist_ok=True)
                    crop.save(crop_path, quality=95)

                    mask_crop_rel = ""
                    if args.save_mask_crops:
                        mask_crop = Image.fromarray(mask_arr.astype(np.uint8)).crop((x0, y0, x1, y1))
                        mask_crop_rel = str(Path(split) / f"class_{label}" /
                                            f"{stem}_c{component_idx:03d}_mask.png")
                        mask_crop.save(out_root / mask_crop_rel)

                    manifest.append({
                        "split": split, "crop_path": str(rel_crop).replace("\\", "/"),
                        "mask_crop_path": mask_crop_rel.replace("\\", "/"),
                        "source_filename": stem, "source_image": str(image_path),
                        "source_mask": str(mask_path), "label": label,
                        "class_name": f"class_{label}", "component_index": component_idx,
                        "component_area": box[4], "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    })
                    split_report["crops"] += 1
                    key = str(label)
                    split_report["class_crops"][key] = split_report["class_crops"].get(key, 0) + 1
            except Exception as exc:
                split_report["errors"].append({
                    "row": row_num,
                    "filename": row.get("filename", ""),
                    "reason": str(exc),
                })

        report["splits"][split] = split_report
        print(f"{split}: {split_report['images']} images -> {split_report['crops']} crops "
              f"(class 6 skipped: {split_report['skipped_class_6']}, "
              f"no components: {split_report['skipped_no_components']})")

    out_root.mkdir(parents=True, exist_ok=True)
    with (out_root / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(manifest[0].keys()) if manifest else [
            "split", "crop_path", "mask_crop_path", "source_filename", "source_image",
            "source_mask", "label", "class_name", "component_index", "component_area",
            "x0", "y0", "x1", "y1"
        ])
        writer.writeheader()
        writer.writerows(manifest)
    (out_root / "crop_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved {len(manifest)} crops")
    print(f"Manifest: {out_root / 'manifest.csv'}")
    print(f"Report:   {out_root / 'crop_report.json'}")
    print("IMPORTANT: inspect crop samples and crop_report.json, especially skipped images, "
          "before training. If masks encode background as nonzero, invert the mask logic.")


if __name__ == "__main__":
    main()
