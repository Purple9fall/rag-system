#!/usr/bin/env python
"""Create PatchCore-normal and five-class ResNet50 splits for Carinthia-S.

Class 6 is written entirely to patchcore_normal.csv.
Classes 1..5 are split at ORIGINAL IMAGE level into train/val/test.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

LABELS = {1, 2, 3, 4, 5, 6}


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True, help="Original Carinthia-S metadata CSV")
    p.add_argument("--root", required=True, help="Root for relative image_path/mask_path")
    p.add_argument("--output", required=True, help="Output splits directory")
    p.add_argument("--train-ratio", type=float, default=0.70)
    p.add_argument("--val-ratio", type=float, default=0.15)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--allow-missing-files", action="store_true")
    p.add_argument("--copy-files", action="store_true")
    return p.parse_args()


def load_metadata(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(path)
    df = pd.read_csv(path, sep=";", dtype={"filename": str})
    if len(df.columns) == 1:
        df = pd.read_csv(path, sep=None, engine="python", dtype={"filename": str})
    required = {"image_path", "mask_path", "filename", "label"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing columns {sorted(missing)}; found {list(df.columns)}")
    df = df.copy()
    for col in ("image_path", "mask_path", "filename"):
        df[col] = df[col].astype(str).str.strip()
    df["label"] = pd.to_numeric(df["label"], errors="raise").astype(int)
    if df["filename"].duplicated().any():
        dup = df.loc[df["filename"].duplicated(), "filename"].head().tolist()
        raise ValueError(f"Duplicate filename values found: {dup}")
    found = set(df.label.unique())
    if not found.issubset(LABELS) or not {1, 2, 3, 4, 5, 6}.issubset(found):
        raise ValueError(f"Expected all labels 1..6, found {sorted(found)}")
    return df


def split_one_class(group: pd.DataFrame, train_ratio: float, val_ratio: float,
                    rng: np.random.Generator):
    """Small-class-safe split; keep train/val/test populated when n >= 3."""
    indices = np.arange(len(group))
    rng.shuffle(indices)
    n = len(group)
    if n == 0:
        return [], [], []
    if n == 1:
        return indices.tolist(), [], []
    if n == 2:
        return indices[:1].tolist(), [], indices[1:].tolist()

    n_train = max(1, int(round(n * train_ratio)))
    n_val = max(1, int(round(n * val_ratio)))
    n_test = n - n_train - n_val

    # Keep at least one sample in each split for classes with >= 3 images.
    if n_test < 1:
        n_test = 1
        if n_train > 1:
            n_train -= 1
        else:
            n_val -= 1
    while n_train + n_val + n_test > n:
        if n_train > 1:
            n_train -= 1
        elif n_val > 1:
            n_val -= 1
        else:
            break
    while n_train + n_val + n_test < n:
        n_train += 1

    train_idx = indices[:n_train].tolist()
    val_idx = indices[n_train:n_train + n_val].tolist()
    test_idx = indices[n_train + n_val:].tolist()
    return train_idx, val_idx, test_idx


def main():
    a = parse_args()
    if a.train_ratio <= 0 or a.val_ratio < 0 or a.train_ratio + a.val_ratio >= 1:
        raise ValueError("Require train_ratio > 0, val_ratio >= 0 and train_ratio + val_ratio < 1.")

    csv_path = Path(a.csv).expanduser().resolve()
    root = Path(a.root).expanduser().resolve()
    output = Path(a.output).expanduser().resolve()
    df = load_metadata(csv_path)

    def resolve(value):
        path = Path(value)
        return (path if path.is_absolute() else root / path).resolve()

    df["image_abs"] = df.image_path.map(lambda x: str(resolve(x)))
    df["mask_abs"] = df.mask_path.map(lambda x: str(resolve(x)))

    missing_images = df.loc[~df.image_abs.map(lambda x: Path(x).is_file()), "image_abs"].tolist()
    missing_masks = df.loc[~df.mask_abs.map(lambda x: Path(x).is_file()), "mask_abs"].tolist()
    if missing_images or missing_masks:
        print(f"[WARN] Missing images={len(missing_images)}, masks={len(missing_masks)}")
        if not a.allow_missing_files:
            raise FileNotFoundError(
                "Missing source files. Check --root or use --allow-missing-files deliberately."
            )

    normal = df[df.label == 6].copy().sort_values("filename").reset_index(drop=True)
    defects = df[df.label.isin([1, 2, 3, 4, 5])].copy()

    rng = np.random.default_rng(a.seed)
    split_parts = {"train": [], "val": [], "test": []}
    per_class = {}
    for label in [1, 2, 3, 4, 5]:
        group = defects[defects.label == label].reset_index(drop=True)
        tr, va, te = split_one_class(group, a.train_ratio, a.val_ratio, rng)
        for split_name, selected in (("train", tr), ("val", va), ("test", te)):
            if selected:
                split_parts[split_name].append(group.iloc[selected])
        per_class[str(label)] = {
            "total_images": len(group), "train": len(tr), "val": len(va), "test": len(te)
        }

    splits = {
        "classifier_train.csv": pd.concat(split_parts["train"], ignore_index=True)
            if split_parts["train"] else defects.iloc[0:0].copy(),
        "classifier_val.csv": pd.concat(split_parts["val"], ignore_index=True)
            if split_parts["val"] else defects.iloc[0:0].copy(),
        "classifier_test.csv": pd.concat(split_parts["test"], ignore_index=True)
            if split_parts["test"] else defects.iloc[0:0].copy(),
        "patchcore_normal.csv": normal,
    }

    # Ensure no source filename is present in more than one manifest.
    seen = {}
    for manifest_name, part in splits.items():
        for filename in part.filename.tolist():
            if filename in seen:
                raise RuntimeError(f"Data leakage: {filename} occurs in {seen[filename]} and {manifest_name}")
            seen[filename] = manifest_name

    output.mkdir(parents=True, exist_ok=True)
    columns = ["image_path", "mask_path", "filename", "label", "image_abs", "mask_abs"]
    for name, part in splits.items():
        part[columns].sort_values("filename").to_csv(
            output / name, index=False, encoding="utf-8-sig"
        )

    report = {
        "source_csv": str(csv_path),
        "dataset_root": str(root),
        "seed": a.seed,
        "ratios": {"train": a.train_ratio, "val": a.val_ratio,
                   "test": 1.0 - a.train_ratio - a.val_ratio},
        "manifest_counts": {name: len(part) for name, part in splits.items()},
        "class_6_normal_images": len(normal),
        "defect_class_distribution": per_class,
        "label_counts": {
            name: {str(int(k)): int(v) for k, v in part.label.value_counts().sort_index().items()}
            for name, part in splits.items()
        },
        "missing_images": missing_images,
        "missing_masks": missing_masks,
        "warnings": [
            "All class-6 images are used for PatchCore memory-bank construction.",
            "There is no independent normal test set if all class-6 images are used in the bank.",
            "Class splits are performed before crop extraction to prevent source-image leakage.",
            "Classes with fewer than 3 source images cannot populate all three classifier splits."
        ]
    }
    (output / "split_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if a.copy_files:
        for manifest_name, part in splits.items():
            folder = "patchcore_normal" if manifest_name == "patchcore_normal.csv" else manifest_name.replace(".csv", "")
            for _, row in part.iterrows():
                image_src, mask_src = Path(row.image_abs), Path(row.mask_abs)
                image_dst = output / folder / "images" / image_src.name
                mask_dst = output / folder / "masks" / mask_src.name
                image_dst.parent.mkdir(parents=True, exist_ok=True)
                mask_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(image_src, image_dst)
                shutil.copy2(mask_src, mask_dst)

    print("\n=== CARINTHIA-S SPLIT COMPLETED ===")
    print("Output:", output)
    print("Class 6 normal images:", len(normal))
    print(pd.DataFrame(per_class).T.to_string())
    print("Manifest counts:", report["manifest_counts"])
    print("IMPORTANT: all class-6 images enter the bank; reserve separate normal images later for false-positive evaluation.")


if __name__ == "__main__":
    main()
