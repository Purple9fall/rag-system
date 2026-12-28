#!/usr/bin/env python
"""Extract defect crops for ResNet50; reject very small crops for manual audit."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from scipy import ndimage


def resolve_path(value: str, abs_value: str, raw_root: Path, kind: str) -> Path:
    if abs_value:
        p = Path(abs_value)
        if p.exists():
            return p
    rel = Path(value)
    candidates = [raw_root / rel, raw_root.parent / rel, raw_root / kind / rel.name]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"Cannot find {kind}: abs={abs_value!r}, relative={value!r}; checked {candidates}"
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
        side = min(max(image_w, image_h), max(x1 - x0, y1 - y0))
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



def augment_crop(image: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Mild SEM-safe augmentation; preserves the defect morphology."""
    k = int(rng.integers(0, 4))
    if k:
        image = image.rotate(90 * k, expand=False)
    if bool(rng.integers(0, 2)):
        image = ImageOps.mirror(image)
    if bool(rng.integers(0, 2)):
        image = ImageOps.flip(image)
    image = ImageEnhance.Brightness(image).enhance(float(rng.uniform(0.92, 1.08)))
    image = ImageEnhance.Contrast(image).enhance(float(rng.uniform(0.92, 1.10)))
    if bool(rng.integers(0, 2)):
        arr = np.asarray(image).astype(np.float32)
        arr += rng.normal(0.0, 2.0, size=arr.shape)
        image = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    return image


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits-dir", default="data/wafer_surface/carinthia-s/splits")
    ap.add_argument("--raw-root", default="data/wafer_surface/carinthia-s/raw")
    ap.add_argument("--output", default="data/wafer_classifier")
    ap.add_argument("--mask-threshold", type=int, default=0)
    ap.add_argument("--min-area", type=int, default=8)
    ap.add_argument("--padding", type=float, default=0.35)
    ap.add_argument("--min-crop-size", type=int, default=48,
                    help="Reject crop if width OR height is smaller than this value.")
    ap.add_argument("--no-square", action="store_true")
    ap.add_argument("--save-mask-crops", action="store_true")
    ap.add_argument("--augmentations-per-crop", type=int, default=2)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    splits_dir, raw_root, out_root = map(Path, (args.splits_dir, args.raw_root, args.output))
    if args.min_crop_size < 1:
        raise ValueError("--min-crop-size must be >= 1")
    if args.augmentations_per_crop < 0:
        raise ValueError("--augmentations-per-crop must be >= 0")
    rng = np.random.default_rng(args.seed)

    split_csvs = {
        "train": splits_dir / "classifier_train.csv",
        "val": splits_dir / "classifier_val.csv",
        "test": splits_dir / "classifier_test.csv",
    }
    for csv_path in split_csvs.values():
        if not csv_path.exists():
            raise FileNotFoundError(csv_path)

    manifest, rejected = [], []
    report = {"mask_threshold": args.mask_threshold, "min_area": args.min_area,
              "padding": args.padding, "min_crop_size": args.min_crop_size, "augmentations_per_crop": args.augmentations_per_crop, "seed": args.seed, "splits": {}}

    for split, csv_path in split_csvs.items():
        split_report = {
            "images": 0, "crops_kept": 0, "crops_rejected_small": 0,
            "skipped_class_6": 0, "skipped_no_components": 0,
            "class_crops_kept": {}, "class_crops_rejected": {}, "augmented_crops": 0, "errors": []
        }
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))

        for row_num, row in enumerate(rows, start=2):
            split_report["images"] += 1
            try:
                label = int(row["label"])
                if label == 6:
                    split_report["skipped_class_6"] += 1
                    continue
                if label not in [1, 2, 3, 4, 5]:
                    raise ValueError(f"Expected defect label 1..5, got {label}")

                image_path = resolve_path(row.get("image_path", ""), row.get("image_abs", ""), raw_root, "images")
                mask_path = resolve_path(row.get("mask_path", ""), row.get("mask_abs", ""), raw_root, "masks")
                with Image.open(image_path) as im:
                    image = im.convert("RGB")
                with Image.open(mask_path) as mm:
                    mask_img = mm.copy()

                mask_arr = np.asarray(mask_img)
                if mask_arr.ndim == 3:
                    mask_arr = mask_arr[..., 0]
                if mask_arr.shape != (image.height, image.width):
                    mask_img = mask_img.resize(image.size, Image.Resampling.NEAREST)
                    mask_arr = np.asarray(mask_img)
                    if mask_arr.ndim == 3:
                        mask_arr = mask_arr[..., 0]

                boxes, _, _ = component_boxes(mask_arr, args.mask_threshold, args.min_area)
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
                    width, height = crop.size
                    crop_name = f"{stem}_c{component_idx:03d}.jpg"
                    rel_crop = Path(split) / f"class_{label}" / crop_name
                    key = str(label)

                    if width < args.min_crop_size or height < args.min_crop_size:
                        rejected_rel = Path("rejected_crops") / split / f"class_{label}" / crop_name
                        rejected_path = out_root / rejected_rel
                        rejected_path.parent.mkdir(parents=True, exist_ok=True)
                        crop.save(rejected_path, quality=95)
                        rejected.append({
                            "split": split, "crop_path": str(rejected_rel).replace("\\", "/"),
                            "source_filename": stem, "label": label,
                            "width": width, "height": height,
                            "reason": f"width/height below min_crop_size={args.min_crop_size}",
                            "component_area": box[4]
                        })
                        split_report["crops_rejected_small"] += 1
                        split_report["class_crops_rejected"][key] = split_report["class_crops_rejected"].get(key, 0) + 1
                        continue

                    crop_path = out_root / rel_crop
                    crop_path.parent.mkdir(parents=True, exist_ok=True)
                    crop.save(crop_path, quality=95)

                    mask_crop_rel = ""
                    if args.save_mask_crops:
                        mask_crop_rel = str(Path(split) / f"class_{label}" /
                                            f"{stem}_c{component_idx:03d}_mask.png")
                        Image.fromarray(mask_arr.astype(np.uint8)).crop((x0, y0, x1, y1)).save(
                            out_root / mask_crop_rel
                        )

                    manifest.append({
                        "split": split, "crop_path": str(rel_crop).replace("\\", "/"),
                        "mask_crop_path": mask_crop_rel.replace("\\", "/"),
                        "source_filename": stem, "source_image": str(image_path),
                        "source_mask": str(mask_path), "label": label,
                        "class_name": f"class_{label}", "component_index": component_idx,
                        "component_area": box[4], "crop_width": width, "crop_height": height,
                        "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "is_augmented": 0, "augmentation_index": 0
                    })
                    split_report["crops_kept"] += 1
                    split_report["class_crops_kept"][key] = split_report["class_crops_kept"].get(key, 0) + 1

                    # Offline augmentation is restricted to train. Augmented files
                    # retain the source image identity and original split.
                    if split == "train":
                        for aug_idx in range(1, args.augmentations_per_crop + 1):
                            aug = augment_crop(crop.copy(), rng)
                            aug_name = f"{stem}_c{component_idx:03d}_aug{aug_idx:02d}.jpg"
                            aug_rel = Path("train") / f"class_{label}" / aug_name
                            aug_path = out_root / aug_rel
                            aug_path.parent.mkdir(parents=True, exist_ok=True)
                            aug.save(aug_path, quality=95)
                            manifest.append({
                                "split": "train",
                                "crop_path": str(aug_rel).replace("\\\\", "/"),
                                "mask_crop_path": "",
                                "source_filename": stem,
                                "source_image": str(image_path),
                                "source_mask": str(mask_path),
                                "label": label,
                                "class_name": f"class_{label}",
                                "component_index": component_idx,
                                "component_area": box[4],
                                "crop_width": width,
                                "crop_height": height,
                                "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                                "is_augmented": 1,
                                "augmentation_index": aug_idx
                            })
                            split_report["augmented_crops"] += 1
            except Exception as exc:
                split_report["errors"].append({
                    "row": row_num, "filename": row.get("filename", ""), "reason": str(exc)
                })

        report["splits"][split] = split_report
        print(f"{split}: images={split_report['images']}, kept={split_report['crops_kept']}, "
              f"rejected_small={split_report['crops_rejected_small']}")

    out_root.mkdir(parents=True, exist_ok=True)
    manifest_fields = [
        "split", "crop_path", "mask_crop_path", "source_filename", "source_image",
        "source_mask", "label", "class_name", "component_index", "component_area",
        "crop_width", "crop_height", "x0", "y0", "x1", "y1", "is_augmented", "augmentation_index"
    ]
    with (out_root / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=manifest_fields)
        writer.writeheader()
        writer.writerows(manifest)

    rejected_fields = ["split", "crop_path", "source_filename", "label", "width", "height", "reason", "component_area"]
    with (out_root / "rejected_crops.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rejected_fields)
        writer.writeheader()
        writer.writerows(rejected)

    report["total_kept_including_augmentation"] = len(manifest)
    report["total_original_crops_kept"] = sum(1 for r in manifest if int(r.get("is_augmented", 0)) == 0)
    report["total_augmented_crops"] = sum(1 for r in manifest if int(r.get("is_augmented", 0)) == 1)
    report["total_rejected_small"] = len(rejected)
    (out_root / "crop_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved manifest rows (original + augmented): {len(manifest)}")
    print("Augmented training crops:", report["total_augmented_crops"])
    print(f"Rejected small crops: {len(rejected)}")
    print("Manifest:", out_root / "manifest.csv")
    print("Rejected list:", out_root / "rejected_crops.csv")
    print("Rejected images are retained under rejected_crops/ for visual inspection.")


if __name__ == "__main__":
    main()
