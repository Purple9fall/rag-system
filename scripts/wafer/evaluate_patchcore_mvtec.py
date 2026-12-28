#!/usr/bin/env python
"""Evaluate the existing Carinthia-S PatchCore memory bank on MVTec AD.

Uses the same PatchCoreEngine and image_tensor preprocessing as the project's
sliding-window inference. Does NOT train or modify the memory bank.
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch
from PIL import Image
from sklearn.metrics import roc_auc_score, roc_curve
from scipy import ndimage

from rag.wafer.models.patchcore_engine import PatchCoreEngine
from rag.wafer.preprocessing.images import image_tensor


def parse_args():
    p = argparse.ArgumentParser(description="PatchCore OOD evaluation on MVTec AD.")
    p.add_argument("--dataset", default="data/ood/mvtec_ad/transistor")
    p.add_argument("--bank", default="models/wafer/patchcore_memory.pt")
    p.add_argument("--output", default="outputs/wafer/ood_mvtec/transistor")
    p.add_argument("--patch-size", type=int, default=64,
                   help="Must match the patch size used to build the memory bank.")
    p.add_argument("--stride", type=int, default=16)
    p.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    p.add_argument("--pixels-per-image", type=int, default=20000,
                   help="Deterministic sampled pixels/image for Pixel AUROC; 0 uses all pixels.")
    p.add_argument("--save-visualizations", action="store_true",
                   help="Save heatmap and overlay for each test image.")
    p.add_argument("--max-images", type=int, default=0,
                   help="Debug limit; 0 evaluates all test images.")
    return p.parse_args()


def window_starts(length: int, patch: int, stride: int):
    if length <= patch:
        return [0]
    starts = list(range(0, length - patch + 1, stride))
    if starts[-1] != length - patch:
        starts.append(length - patch)
    return starts


def sliding_heatmap(image: Image.Image, engine, patch: int, stride: int):
    """Mirror the project's existing sliding-window inference aggregation."""
    w, h = image.size
    heat_sum = np.zeros((h, w), dtype=np.float32)
    heat_count = np.zeros((h, w), dtype=np.uint16)
    max_window_score = 0.0

    for y in window_starts(h, patch, stride):
        for x in window_starts(w, patch, stride):
            crop = image.crop((x, y, min(x + patch, w), min(y + patch, h)))
            valid_w, valid_h = crop.size
            if crop.size != (patch, patch):
                canvas = Image.new("RGB", (patch, patch))
                canvas.paste(crop, (0, 0))
                crop = canvas

            tensor = image_tensor(crop, patch)
            score, local_map = engine.predict(tensor, output_size=(patch, patch))
            max_window_score = max(max_window_score, float(score))
            local = local_map.numpy().astype(np.float32)
            heat_sum[y:y + valid_h, x:x + valid_w] += local[:valid_h, :valid_w]
            heat_count[y:y + valid_h, x:x + valid_w] += 1

    heat = heat_sum / np.maximum(heat_count, 1)
    return heat, max_window_score


def find_mask(mask_root: Path, defect_type: str, image_path: Path):
    candidates = [
        mask_root / defect_type / f"{image_path.stem}_mask.png",
        mask_root / defect_type / f"{image_path.stem}.png",
    ]
    for c in candidates:
        if c.is_file():
            return c
    # Case-insensitive stem fallback
    matches = [x for x in (mask_root / defect_type).glob("*")
               if x.is_file() and x.stem.lower() in
               {image_path.stem.lower(), (image_path.stem + "_mask").lower()}]
    return matches[0] if len(matches) == 1 else None


def load_gt(mask_path: Path | None, size):
    w, h = size
    if mask_path is None:
        return np.zeros((h, w), dtype=np.uint8)
    with Image.open(mask_path) as im:
        mask = im.convert("L")
        if mask.size != size:
            mask = mask.resize(size, Image.Resampling.NEAREST)
        arr = np.asarray(mask)
    return (arr > 0).astype(np.uint8)


def sampled_pixel_data(score_maps, gt_maps, per_image, seed=42):
    rng = np.random.default_rng(seed)
    scores, labels = [], []
    for score, gt in zip(score_maps, gt_maps):
        flat_s = score.reshape(-1)
        flat_y = gt.reshape(-1)
        if per_image and len(flat_s) > per_image:
            # Stratified sampling keeps rare positive pixels represented.
            pos = np.flatnonzero(flat_y == 1)
            neg = np.flatnonzero(flat_y == 0)
            n_pos = min(len(pos), max(1, per_image // 2)) if len(pos) else 0
            n_neg = min(len(neg), per_image - n_pos)
            chosen = []
            if n_pos:
                chosen.append(rng.choice(pos, n_pos, replace=False))
            if n_neg:
                chosen.append(rng.choice(neg, n_neg, replace=False))
            idx = np.concatenate(chosen) if chosen else np.array([], dtype=int)
            if len(idx) < per_image and len(flat_s) > len(idx):
                remaining = np.setdiff1d(np.arange(len(flat_s)), idx, assume_unique=False)
                extra = rng.choice(remaining, min(per_image - len(idx), len(remaining)), replace=False)
                idx = np.concatenate([idx, extra])
            scores.append(flat_s[idx])
            labels.append(flat_y[idx])
        else:
            scores.append(flat_s)
            labels.append(flat_y)
    return np.concatenate(scores), np.concatenate(labels)


def compute_aupro(score_maps, gt_maps, max_fpr=0.30, thresholds=200):
    """Approximate MVTec-style AUPRO, normalized over FPR [0, max_fpr]."""
    total_neg = sum(int((g == 0).sum()) for g in gt_maps)
    if total_neg == 0 or not any(np.any(g) for g in gt_maps):
        return None
    all_min = min(float(s.min()) for s in score_maps)
    all_max = max(float(s.max()) for s in score_maps)
    if all_max <= all_min:
        return 0.0
    ths = np.linspace(all_min, all_max, thresholds)
    points = []
    for th in ths:
        fp = 0
        pro_values = []
        for score, gt in zip(score_maps, gt_maps):
            pred = score >= th
            fp += int(np.logical_and(pred, gt == 0).sum())
            labels, n_regions = ndimage.label(gt.astype(bool))
            if n_regions:
                for region_id in range(1, n_regions + 1):
                    region = labels == region_id
                    pro_values.append(float(np.logical_and(pred, region).sum()) / float(region.sum()))
        fpr = fp / total_neg
        pro = float(np.mean(pro_values)) if pro_values else 0.0
        points.append((fpr, pro))
    points.sort(key=lambda x: x[0])
    # Collapse duplicate FPR values by retaining the largest PRO.
    collapsed = {}
    for fpr, pro in points:
        collapsed[fpr] = max(pro, collapsed.get(fpr, 0.0))
    xs = np.array(sorted(collapsed))
    ys = np.array([collapsed[x] for x in xs])
    if len(xs) == 1:
        return 0.0
    # Interpolate endpoint at max_fpr and integrate only the requested range.
    keep = xs < max_fpr
    x_clip = np.concatenate([xs[keep], [max_fpr]])
    y_clip = np.concatenate([ys[keep], [np.interp(max_fpr, xs, ys)]])
    if x_clip[0] > 0:
        x_clip = np.insert(x_clip, 0, 0.0)
        y_clip = np.insert(y_clip, 0, ys[0])
    return float(np.trapz(y_clip, x_clip) / max_fpr)


def save_visualization(image, heat, out_path):
    lo, hi = float(heat.min()), float(heat.max())
    norm = (heat - lo) / (hi - lo) if hi > lo else np.zeros_like(heat)
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    axes[0].imshow(image)
    axes[0].set_title("MVTec input")
    axes[1].imshow(norm, cmap="inferno", vmin=0, vmax=1)
    axes[1].set_title("PatchCore heatmap")
    axes[2].imshow(image)
    axes[2].imshow(norm, cmap="inferno", alpha=0.45, vmin=0, vmax=1)
    axes[2].set_title("Overlay")
    for ax in axes:
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(out_path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def main():
    args = parse_args()
    root = Path(args.dataset)
    bank = Path(args.bank)
    out = Path(args.output)
    if not root.is_dir():
        raise FileNotFoundError(f"MVTec category folder not found: {root}")
    if not bank.is_file():
        raise FileNotFoundError(f"PatchCore memory bank not found: {bank}")
    if args.patch_size <= 0 or args.stride <= 0 or args.stride > args.patch_size:
        raise ValueError("Require patch-size > 0 and 0 < stride <= patch-size.")

    device = torch.device(
        "cuda" if args.device == "cuda" or
        (args.device == "auto" and torch.cuda.is_available()) else "cpu"
    )
    if args.device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but PyTorch CUDA is unavailable.")

    test_root = root / "test"
    gt_root = root / "ground_truth"
    if not test_root.is_dir() or not gt_root.is_dir():
        raise FileNotFoundError("Expected test/ and ground_truth/ under category folder.")

    image_paths = []
    for class_dir in sorted(p for p in test_root.iterdir() if p.is_dir()):
        image_paths.extend(sorted(
            p for p in class_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp"}
        ))
    if args.max_images > 0:
        image_paths = image_paths[:args.max_images]
    if not image_paths:
        raise RuntimeError(f"No test images found under {test_root}")

    out.mkdir(parents=True, exist_ok=True)
    vis_dir = out / "visualizations"
    if args.save_visualizations:
        vis_dir.mkdir(parents=True, exist_ok=True)

    engine = PatchCoreEngine(str(bank), device=device)
    if engine.memory_bank is None:
        raise RuntimeError("Memory bank failed to load.")

    rows, score_maps, gt_maps = [], [], []
    started = time.time()
    for i, image_path in enumerate(image_paths, start=1):
        defect_type = image_path.parent.name
        with Image.open(image_path) as im:
            image = im.convert("RGB")
        heat, max_window_score = sliding_heatmap(
            image, engine, args.patch_size, args.stride
        )
        mask_path = None if defect_type == "good" else find_mask(
            gt_root, defect_type, image_path
        )
        if defect_type != "good" and mask_path is None:
            raise FileNotFoundError(
                f"Ground-truth mask not found for {image_path}. "
                f"Expected matching filename under {gt_root / defect_type}."
            )
        gt = load_gt(mask_path, image.size)
        image_score = float(heat.max())
        label = 0 if defect_type == "good" else 1

        rows.append({
            "image": str(image_path),
            "category": defect_type,
            "label": label,
            "image_score_max_heatmap": image_score,
            "max_window_score": max_window_score,
            "gt_mask": str(mask_path) if mask_path else "",
            "width": image.width,
            "height": image.height,
            "inference_seconds": None,
        })
        score_maps.append(heat)
        gt_maps.append(gt)
        if args.save_visualizations:
            save_visualization(image, heat, vis_dir / f"{image_path.stem}_overlay.png")

        if i % 5 == 0 or i == len(image_paths):
            print(f"[{i}/{len(image_paths)}] {image_path.name} | "
                  f"{defect_type} | score={image_score:.6f}")

    elapsed = time.time() - started
    labels_img = np.array([r["label"] for r in rows], dtype=np.uint8)
    scores_img = np.array([r["image_score_max_heatmap"] for r in rows], dtype=np.float64)
    image_auroc = float(roc_auc_score(labels_img, scores_img)) if len(np.unique(labels_img)) == 2 else None
    if image_auroc is not None:
        fpr, tpr, thresholds = roc_curve(labels_img, scores_img)
        idx = int(np.argmin(np.abs(tpr - 0.95)))
        fpr_at_95 = float(fpr[idx])
        threshold_at_95 = float(thresholds[idx])
    else:
        fpr_at_95, threshold_at_95 = None, None

    pix_scores, pix_labels = sampled_pixel_data(
        score_maps, gt_maps, args.pixels_per_image
    )
    pixel_auroc = float(roc_auc_score(pix_labels, pix_scores)) if len(np.unique(pix_labels)) == 2 else None
    aupro = compute_aupro(score_maps, gt_maps)

    # Category-level image AUROC where both normal and anomaly samples exist.
    by_category = {}
    for defect in sorted({r["category"] for r in rows}):
        subset = [r for r in rows if r["category"] in {"good", defect}]
        if defect == "good":
            continue
        y = np.array([r["label"] for r in subset])
        s = np.array([r["image_score_max_heatmap"] for r in subset])
        by_category[defect] = {
            "images": len(subset),
            "anomaly_images": int(y.sum()),
            "image_auroc_vs_good": float(roc_auc_score(y, s)) if len(np.unique(y)) == 2 else None,
        }

    for row in rows:
        row["inference_seconds"] = round(elapsed / len(rows), 6)

    with (out / "predictions.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "dataset": str(root),
        "category": root.name,
        "memory_bank": str(bank),
        "device": str(device),
        "patch_size": args.patch_size,
        "stride": args.stride,
        "num_images": len(rows),
        "num_normal": int((labels_img == 0).sum()),
        "num_anomaly": int((labels_img == 1).sum()),
        "image_auroc": image_auroc,
        "fpr_at_95_tpr": fpr_at_95,
        "score_threshold_at_95_tpr_test_roc": threshold_at_95,
        "pixel_auroc_sampled": pixel_auroc,
        "pixels_per_image_for_pixel_auroc": args.pixels_per_image,
        "aupro_fpr_limit": 0.30,
        "aupro_approx": aupro,
        "category_image_auroc_vs_good": by_category,
        "total_inference_seconds": round(elapsed, 3),
        "average_seconds_per_image": round(elapsed / len(rows), 6),
        "notes": [
            "The Carinthia-S memory bank is loaded unchanged; MVTec images are inference-only.",
            "Pixel AUROC is sampled per image by default; set --pixels-per-image 0 for all pixels.",
            "AUPRO is an approximate implementation integrated up to FPR=0.30.",
            "FPR@95TPR and its threshold are derived from this evaluation ROC, not a deployment-calibrated threshold.",
            "The existing sliding-window preprocessing is reused; patch-size must match memory-bank construction."
        ],
    }
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n========== MVTec OOD RESULTS ==========")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\nSaved: {out / 'predictions.csv'}")
    print(f"Saved: {out / 'summary.json'}")
    if args.save_visualizations:
        print(f"Visualizations: {vis_dir}")


if __name__ == "__main__":
    main()
