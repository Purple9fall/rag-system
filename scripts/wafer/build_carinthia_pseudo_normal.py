#!/usr/bin/env python
"""
Extract pseudo-normal image patches from Carinthia-S using segmentation masks.

Input:
  pseudo_train.csv produced by prepare_carinthia.py
  It must contain image_abs and mask_abs columns (or image_path/mask_path).

Method:
  1. Read image and its defect mask.
  2. Treat mask pixels > mask-threshold as defect.
  3. Dilate defect mask by dilation-px to create a safety margin.
  4. Slide a patch window over the image.
  5. Keep only patches whose defect-mask coverage is <= max-defect-fraction.
     Default is 0.0: every pixel in a retained patch must be outside the
     dilated defect mask.
  6. Save patches and a CSV manifest.

IMPORTANT:
  - This creates pseudo-normal candidates, NOT verified normal ground truth.
  - Confirm the mask encoding/foreground polarity before running.
  - If defect pixels are BLACK rather than nonzero/white, use --invert-mask.
  - Inspect output samples and mask overlays before using them to build a
    PatchCore memory bank.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd


def parse_args():
    p = argparse.ArgumentParser(
        description="Extract pseudo-normal patches outside annotated defect masks."
    )
    p.add_argument("--csv", required=True, help="pseudo_train.csv from prepare_carinthia.py")
    p.add_argument("--output", required=True, help="Directory to save extracted patches")
    p.add_argument("--patch-size", type=int, default=64,
                   help="Square patch size in pixels (default: 64)")
    p.add_argument("--stride", type=int, default=32,
                   help="Sliding-window stride in pixels (default: 32)")
    p.add_argument("--dilation-px", type=int, default=16,
                   help="Dilate defect mask by this many pixels (default: 16)")
    p.add_argument("--mask-threshold", type=int, default=0,
                   help="Mask values greater than this are treated as defect (default: 0)")
    p.add_argument("--invert-mask", action="store_true",
                   help="Use this if defect pixels are encoded as black/zero")
    p.add_argument("--max-defect-fraction", type=float, default=0.0,
                   help="Maximum fraction of defect pixels allowed in a patch; default 0")
    p.add_argument("--max-patches-per-image", type=int, default=0,
                   help="Maximum patches per image; 0 means unlimited")
    p.add_argument("--max-total-patches", type=int, default=0,
                   help="Maximum total patches; 0 means unlimited")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--image-column", default="image_abs")
    p.add_argument("--mask-column", default="mask_abs")
    p.add_argument("--filename-column", default="filename")
    p.add_argument("--label-column", default="label")
    p.add_argument("--keep-color", action="store_true",
                   help="Save color patches; default converts image patches to grayscale")
    p.add_argument("--image-extension", default=".png",
                   help="Saved patch extension: .png or .jpg")
    p.add_argument("--dry-run", action="store_true",
                   help="Count eligible patches without writing image files")
    return p.parse_args()


def load_table(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"CSV not found: {path}")
    df = pd.read_csv(path)
    if len(df.columns) == 1:
        df = pd.read_csv(path, sep=";", engine="python")
    return df


def resolve_path(row, abs_col: str, rel_col: str, csv_dir: Path) -> Path:
    value = row.get(abs_col)
    if pd.notna(value) and str(value).strip():
        path = Path(str(value))
    else:
        value = row.get(rel_col)
        if pd.isna(value) or not str(value).strip():
            raise ValueError(f"Missing both {abs_col} and {rel_col} in CSV row.")
        path = Path(str(value))
        if not path.is_absolute():
            # Relative paths are first resolved from the dataset root, inferred
            # as the parent of the CSV's "splits" directory.
            dataset_root = csv_dir.parent
            path = dataset_root / path
    return path.resolve()


def read_defect_mask(mask_path: Path, threshold: int, invert: bool) -> np.ndarray:
    mask = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
    if mask is None:
        raise FileNotFoundError(f"Cannot read mask: {mask_path}")

    if mask.ndim == 3:
        # Handle RGB/RGBA/palette-like masks conservatively: any channel above
        # threshold marks the pixel as foreground.
        foreground = np.any(mask[..., :3] > threshold, axis=2)
    else:
        foreground = mask > threshold

    if invert:
        foreground = ~foreground
    return foreground.astype(np.uint8)


def make_dilated_mask(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask
    kernel_size = radius * 2 + 1
    kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (kernel_size, kernel_size)
    )
    return cv2.dilate(mask, kernel, iterations=1)


def main():
    a = parse_args()
    if a.patch_size <= 0 or a.stride <= 0:
        raise ValueError("patch-size and stride must be positive.")
    if a.dilation_px < 0:
        raise ValueError("dilation-px cannot be negative.")
    if not 0.0 <= a.max_defect_fraction <= 1.0:
        raise ValueError("max-defect-fraction must be between 0 and 1.")
    if a.image_extension.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("image-extension must be .png, .jpg, or .jpeg")

    random.seed(a.seed)
    np.random.seed(a.seed)

    csv_path = Path(a.csv).expanduser().resolve()
    output = Path(a.output).expanduser().resolve()
    df = load_table(csv_path)

    filename_col = a.filename_column
    if filename_col not in df.columns:
        raise ValueError(f"CSV has no '{filename_col}' column. Columns: {list(df.columns)}")

    rows_out = []
    image_report = []
    total_saved = 0
    skipped = 0
    patch_size = a.patch_size

    for row_index, row in df.iterrows():
        filename = str(row[filename_col])
        try:
            image_path = resolve_path(row, a.image_column, "image_path", csv_path.parent)
            mask_path = resolve_path(row, a.mask_column, "mask_path", csv_path.parent)

            image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if image is None:
                raise FileNotFoundError(f"Cannot read image: {image_path}")

            defect_mask = read_defect_mask(mask_path, a.mask_threshold, a.invert_mask)

            height, width = image.shape[:2]
            if defect_mask.shape != (height, width):
                raise ValueError(
                    f"Image/mask size mismatch for {filename}: "
                    f"image={width}x{height}, mask={defect_mask.shape[1]}x{defect_mask.shape[0]}. "
                    "Do not resize silently; verify the dataset's mask alignment first."
                )

            safe_mask = make_dilated_mask(defect_mask, a.dilation_px)
            candidates = []
            for y in range(0, height - patch_size + 1, a.stride):
                for x in range(0, width - patch_size + 1, a.stride):
                    patch_mask = safe_mask[y:y + patch_size, x:x + patch_size]
                    defect_fraction = float(np.count_nonzero(patch_mask)) / float(patch_size * patch_size)
                    if defect_fraction <= a.max_defect_fraction:
                        candidates.append((x, y, defect_fraction))

            random.shuffle(candidates)
            if a.max_patches_per_image > 0:
                candidates = candidates[:a.max_patches_per_image]

            saved_this_image = 0
            for patch_index, (x, y, defect_fraction) in enumerate(candidates):
                if a.max_total_patches > 0 and total_saved >= a.max_total_patches:
                    break

                patch = image[y:y + patch_size, x:x + patch_size]
                if not a.keep_color:
                    patch = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)

                relative_path = (
                    Path("patches") / f"{filename}_x{x}_y{y}{a.image_extension.lower()}"
                )
                absolute_output = output / relative_path

                if not a.dry_run:
                    absolute_output.parent.mkdir(parents=True, exist_ok=True)
                    if not cv2.imwrite(str(absolute_output), patch):
                        raise IOError(f"Failed to write patch: {absolute_output}")

                rows_out.append({
                    "patch_path": str(relative_path).replace("\\", "/"),
                    "source_filename": filename,
                    "source_image": str(image_path),
                    "source_mask": str(mask_path),
                    "label": int(row[a.label_column]) if a.label_column in df.columns else "",
                    "x": x,
                    "y": y,
                    "patch_size": patch_size,
                    "dilated_defect_fraction": defect_fraction,
                })
                saved_this_image += 1
                total_saved += 1

            image_report.append({
                "filename": filename,
                "label": int(row[a.label_column]) if a.label_column in df.columns else "",
                "candidate_patches": len(candidates),
                "saved_patches": saved_this_image,
                "original_defect_pixels": int(np.count_nonzero(defect_mask)),
                "dilated_defect_pixels": int(np.count_nonzero(safe_mask)),
                "image_width": width,
                "image_height": height,
                "status": "ok",
            })

            if a.max_total_patches > 0 and total_saved >= a.max_total_patches:
                print("[INFO] Reached --max-total-patches limit.")
                break

        except Exception as exc:
            skipped += 1
            image_report.append({
                "filename": filename,
                "status": "error",
                "error": str(exc),
            })
            print(f"[ERROR] {filename}: {exc}", file=sys.stderr)

    if not a.dry_run:
        output.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows_out).to_csv(
            output / "patch_manifest.csv", index=False, encoding="utf-8-sig"
        )
        pd.DataFrame(image_report).to_csv(
            output / "image_report.csv", index=False, encoding="utf-8-sig"
        )

    print("\n=== PSEUDO-NORMAL PATCH EXTRACTION ===")
    print(f"Input images: {len(df)}")
    print(f"Images skipped/errors: {skipped}")
    print(f"Patch size / stride: {patch_size} / {a.stride}")
    print(f"Mask dilation: {a.dilation_px}px")
    print(f"Max allowed defect fraction: {a.max_defect_fraction}")
    print(f"Patches {'eligible' if a.dry_run else 'saved'}: {total_saved}")
    if not a.dry_run:
        print(f"Output directory: {output}")
        print(f"Manifest: {output / 'patch_manifest.csv'}")
    print("\nWARNING: These are pseudo-normal candidates, not guaranteed normal patches.")


if __name__ == "__main__":
    main()
