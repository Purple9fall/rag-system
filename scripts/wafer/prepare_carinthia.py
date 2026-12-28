#!/usr/bin/env python
"""Create non-overlapping Carinthia-S manifests for PatchCore and ResNet50.

Expected CSV columns (the supplied metadata uses ';'):
image_path;mask_path;filename;label

Example PowerShell:
python scripts/wafer/prepare_carinthia.py `
  --csv data/wafer_surface/carinthia-s/raw/carinthia-s.csv `
  --root data/wafer_surface/carinthia-s/raw `
  --output data/wafer_surface/carinthia-s/splits

This script creates manifests only. It does not generate pseudo-normal patches
or train either model.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

LABELS = {1, 2, 3, 4, 5, 6}


def args_parser():
    p = argparse.ArgumentParser()
    p.add_argument("--csv", required=True)
    p.add_argument("--root", required=True,
                   help="Root used to resolve image_path and mask_path in the CSV")
    p.add_argument("--output", required=True)
    p.add_argument("--pseudo-count", type=int, default=2000)
    p.add_argument("--classifier-count", type=int, default=2500)
    p.add_argument("--holdout-count", type=int, default=91)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--rare-class-threshold", type=int, default=10,
                   help="Keep every sample of classes at or below this size in classifier pool")
    p.add_argument("--allow-missing-files", action="store_true")
    p.add_argument("--copy-files", action="store_true",
                   help="Also copy image/mask files into output subfolders")
    return p.parse_args()


def load_csv(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"CSV not found: {path}")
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
        raise ValueError("Duplicate filename values found in metadata.")
    if set(df["label"].unique()) != LABELS:
        raise ValueError(f"Expected labels {sorted(LABELS)}, found {sorted(df.label.unique())}")
    return df


def main():
    a = args_parser()
    csv_path = Path(a.csv).expanduser().resolve()
    root = Path(a.root).expanduser().resolve()
    output = Path(a.output).expanduser().resolve()

    required_total = a.pseudo_count + a.classifier_count + a.holdout_count
    if min(a.pseudo_count, a.classifier_count, a.holdout_count) < 0:
        raise ValueError("Split counts cannot be negative.")

    df = load_csv(csv_path)
    if len(df) != required_total:
        raise ValueError(
            f"CSV has {len(df)} rows, but requested total is {required_total}. "
            "Adjust --*-count values or check the metadata."
        )

    def absolute_path(value):
        path = Path(value)
        return str((path if path.is_absolute() else root / path).resolve())

    df["image_abs"] = df.image_path.map(absolute_path)
    df["mask_abs"] = df.mask_path.map(absolute_path)

    missing_images = df.loc[~df.image_abs.map(lambda x: Path(x).is_file()), "image_abs"].tolist()
    missing_masks = df.loc[~df.mask_abs.map(lambda x: Path(x).is_file()), "mask_abs"].tolist()
    if missing_images or missing_masks:
        print(f"[WARN] Missing images: {len(missing_images)}; missing masks: {len(missing_masks)}")
        if missing_images:
            print("Example missing image:", missing_images[:3])
        if missing_masks:
            print("Example missing mask:", missing_masks[:3])
        if not a.allow_missing_files:
            raise FileNotFoundError(
                "Missing files. Check --root and CSV paths, or pass --allow-missing-files "
                "to create manifests despite missing files."
            )

    # Preserve every example from very small classes in the classifier pool.
    # This reduces the chance that classes 2 and 5 disappear from ResNet50 data.
    sizes = df.label.value_counts()
    rare_labels = sizes[sizes <= a.rare_class_threshold].index.tolist()
    rare = df[df.label.isin(rare_labels)]
    common = df[~df.label.isin(rare_labels)]

    if len(rare) > a.classifier_count:
        raise ValueError("Rare-class samples exceed classifier-count.")
    n_common_classifier = a.classifier_count - len(rare)
    if n_common_classifier > len(common):
        raise ValueError("Not enough non-rare samples for classifier set.")

    common_classifier, remainder = train_test_split(
        common,
        train_size=n_common_classifier,
        random_state=a.seed,
        stratify=common.label,
    )
    classifier = pd.concat([rare, common_classifier], ignore_index=True)
    classifier = classifier.sample(frac=1, random_state=a.seed).reset_index(drop=True)

    if len(remainder) != a.pseudo_count + a.holdout_count:
        raise RuntimeError(f"Unexpected remainder size: {len(remainder)}")

    pseudo, holdout = train_test_split(
        remainder,
        train_size=a.pseudo_count,
        random_state=a.seed,
        stratify=remainder.label,
    )

    # Stratified 70/15/15 split, performed at original-image level.
    trainval, test = train_test_split(
        classifier, test_size=0.15, random_state=a.seed, stratify=classifier.label
    )
    train, val = train_test_split(
        trainval, test_size=(0.15 / 0.85), random_state=a.seed,
        stratify=trainval.label
    )

    splits = {
        "pseudo_train.csv": pseudo,
        "classifier_train.csv": train,
        "classifier_val.csv": val,
        "classifier_test.csv": test,
        "holdout.csv": holdout,
    }

    # Verify no original image is shared by any split.
    all_names = [name for part in splits.values() for name in part.filename.tolist()]
    if len(all_names) != len(set(all_names)):
        raise RuntimeError("Data leakage: duplicate filename across splits.")

    expected = {
        "pseudo_train.csv": a.pseudo_count,
        "classifier_train.csv": round(a.classifier_count * 0.70),
        "classifier_val.csv": round(a.classifier_count * 0.15),
        "classifier_test.csv": a.classifier_count - round(a.classifier_count * 0.70)
                              - round(a.classifier_count * 0.15),
        "holdout.csv": a.holdout_count,
    }
    for name, part in splits.items():
        if len(part) != expected[name]:
            raise RuntimeError(
                f"{name} contains {len(part)} rows; expected {expected[name]}."
            )

    output.mkdir(parents=True, exist_ok=True)
    cols = ["image_path", "mask_path", "filename", "label", "image_abs", "mask_abs"]
    for name, part in splits.items():
        part[cols].sort_values("filename").to_csv(
            output / name, index=False, encoding="utf-8-sig"
        )

    report = {
        "source_csv": str(csv_path),
        "dataset_root": str(root),
        "seed": a.seed,
        "counts": {name: len(part) for name, part in splits.items()},
        "label_counts": {
            name: {str(int(k)): int(v) for k, v in part.label.value_counts().sort_index().items()}
            for name, part in splits.items()
        },
        "rare_labels_kept_in_classifier_pool": sorted(int(x) for x in rare_labels),
        "warnings": [
            "pseudo_train is a candidate pool, NOT verified normal data.",
            "Use masks to exclude defect regions (with a dilation margin) before building PatchCore memory bank.",
            "Do not use holdout for training, tuning, or memory-bank construction.",
            "Split original images before extracting crops to avoid data leakage.",
        ],
    }
    (output / "split_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    if a.copy_files:
        for split_name, part in {
            "pseudo": pseudo, "train": train, "val": val, "test": test, "holdout": holdout
        }.items():
            for _, row in part.iterrows():
                image_src, mask_src = Path(row.image_abs), Path(row.mask_abs)
                image_dst = output / split_name / "images" / image_src.name
                mask_dst = output / split_name / "masks" / mask_src.name
                image_dst.parent.mkdir(parents=True, exist_ok=True)
                mask_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(image_src, image_dst)
                shutil.copy2(mask_src, mask_dst)

    print("\\n=== CARINTHIA-S SPLIT COMPLETED ===")
    print("Output:", output)
    print(pd.DataFrame(report["label_counts"]).fillna(0).astype(int).to_string())
    print("\\nCounts:", report["counts"])
    print("\\n[IMPORTANT] Pseudo images are not automatically normal. "
          "Mask-based defect exclusion is still required.")


if __name__ == "__main__":
    main()
