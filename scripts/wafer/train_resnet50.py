#!/usr/bin/env python
"""Train a five-class ResNet50 using original Carinthia-S labels 1..5."""
from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
import torch
from torch import nn
from torch.utils.data import Dataset, DataLoader
from torchvision import models, transforms
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix,
                             f1_score)


ORIGINAL_LABELS = [1, 2, 3, 4, 5]
LABEL_TO_INDEX = {label: index for index, label in enumerate(ORIGINAL_LABELS)}
NUM_CLASSES = len(ORIGINAL_LABELS)


class CropDataset(Dataset):
    def __init__(self, rows, root, transform):
        self.rows = rows
        self.root = Path(root)
        self.transform = transform

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, idx):
        row = self.rows[idx]
        image = Image.open(self.root / row["crop_path"]).convert("RGB")
        # Convert original labels 1..5 to contiguous PyTorch targets 0..4.
        label = LABEL_TO_INDEX[int(row["label"])]
        return self.transform(image), label


def load_rows(manifest_path):
    with Path(manifest_path).open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="data/wafer_classifier/manifest.csv")
    ap.add_argument("--data-root", default="data/wafer_classifier")
    ap.add_argument("--output", default="models/wafer/resnet50")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--num-workers", type=int, default=0)
    ap.add_argument("--patience", type=int, default=8)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--no-pretrained", action="store_true")
    args = ap.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}")
    if device.type == "cuda":
        print(f"GPU: {torch.cuda.get_device_name(0)}")

    all_rows = load_rows(args.manifest)

    # Defensive filtering also handles an older manifest containing class 6.
    unexpected = sorted({int(r["label"]) for r in all_rows} - set(ORIGINAL_LABELS) - {6})
    if unexpected:
        raise ValueError(f"Unexpected labels in manifest: {unexpected}")
    class_6_rows = sum(int(r["label"]) == 6 for r in all_rows)
    all_rows = [r for r in all_rows if int(r["label"]) in ORIGINAL_LABELS]
    print(f"Excluded {class_6_rows} class-6 (normal) crops from manifest.")

    train_rows = [r for r in all_rows if r["split"] == "train"]
    val_rows = [r for r in all_rows if r["split"] == "val"]
    test_rows = [r for r in all_rows if r["split"] == "test"]
    if not train_rows or not val_rows or not test_rows:
        raise ValueError("Manifest must contain non-empty train, val and test splits.")

    # Ensure no source image crosses splits.
    source_splits = {}
    for r in all_rows:
        source = r["source_filename"]
        source_splits.setdefault(source, set()).add(r["split"])
    leakage = {k: v for k, v in source_splits.items() if len(v) > 1}
    if leakage:
        raise ValueError(f"Source-image leakage across splits detected: {list(leakage)[:10]}")

    train_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.RandomHorizontalFlip(),
        transforms.RandomVerticalFlip(),
        transforms.RandomRotation(15),
        transforms.ColorJitter(brightness=0.12, contrast=0.12),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])

    train_ds = CropDataset(train_rows, args.data_root, train_tf)
    val_ds = CropDataset(val_rows, args.data_root, eval_tf)
    test_ds = CropDataset(test_rows, args.data_root, eval_tf)

    pin = device.type == "cuda"
    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True,
                              num_workers=args.num_workers, pin_memory=pin)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False,
                            num_workers=args.num_workers, pin_memory=pin)
    test_loader = DataLoader(test_ds, batch_size=args.batch_size, shuffle=False,
                             num_workers=args.num_workers, pin_memory=pin)

    train_counts = Counter(int(r["label"]) for r in train_rows)
    counts = torch.tensor([train_counts.get(c, 0) for c in ORIGINAL_LABELS],
                          dtype=torch.float32, device=device)
    if (counts == 0).any():
        missing = [label for label in ORIGINAL_LABELS if train_counts.get(label, 0) == 0]
        raise ValueError(
            f"Training split is missing defect classes {missing}. "
            f"Crop counts by original label: {dict(train_counts)}"
        )
    # Inverse-square-root weighting is less extreme than plain inverse frequency.
    weights = torch.sqrt(counts.sum() / (NUM_CLASSES * counts))
    criterion = nn.CrossEntropyLoss(weight=weights)

    weights_enum = None if args.no_pretrained else models.ResNet50_Weights.DEFAULT
    model = models.resnet50(weights=weights_enum)
    model.fc = nn.Linear(model.fc.in_features, NUM_CLASSES)
    model = model.to(device)

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="max", factor=0.5, patience=3
    )

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    best_f1 = -1.0
    best_epoch = 0
    epochs_without_improvement = 0
    history = []

    def run_eval(loader):
        model.eval()
        losses, ys, preds = [], [], []
        with torch.inference_mode():
            for x, y in loader:
                x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
                logits = model(x)
                losses.append(criterion(logits, y).item())
                preds.extend(logits.argmax(1).cpu().tolist())
                ys.extend(y.cpu().tolist())
        return float(np.mean(losses)), np.asarray(ys), np.asarray(preds)

    for epoch in range(1, args.epochs + 1):
        model.train()
        running_loss, seen = 0.0, 0
        for x, y in train_loader:
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            logits = model(x)
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * x.size(0)
            seen += x.size(0)

        val_loss, y_true, y_pred = run_eval(val_loader)
        val_macro_f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)
        scheduler.step(val_macro_f1)
        train_loss = running_loss / max(seen, 1)
        lr_now = optimizer.param_groups[0]["lr"]
        print(f"Epoch {epoch:03d}/{args.epochs} | train_loss={train_loss:.4f} "
              f"| val_loss={val_loss:.4f} | val_macro_f1={val_macro_f1:.4f} "
              f"| lr={lr_now:.2e}")

        history.append({"epoch": epoch, "train_loss": train_loss,
                        "val_loss": val_loss, "val_macro_f1": val_macro_f1,
                        "lr": lr_now})

        if val_macro_f1 > best_f1:
            best_f1, best_epoch = val_macro_f1, epoch
            epochs_without_improvement = 0
            torch.save({
                "model_state_dict": model.state_dict(),
                "num_classes": NUM_CLASSES,
                "class_labels": ORIGINAL_LABELS,
                "label_to_index": LABEL_TO_INDEX,
                "best_epoch": best_epoch,
                "best_val_macro_f1": best_f1,
            }, out / "best_resnet50.pt")
        else:
            epochs_without_improvement += 1
            if epochs_without_improvement >= args.patience:
                print(f"Early stopping at epoch {epoch}")
                break

    # Evaluate test only once using best validation checkpoint.
    checkpoint = torch.load(out / "best_resnet50.pt", map_location=device, weights_only=True)
    model.load_state_dict(checkpoint["model_state_dict"])
    test_loss, y_true, y_pred = run_eval(test_loader)
    labels = list(range(NUM_CLASSES))
    report = classification_report(y_true, y_pred, labels=labels,
                                   target_names=[f"class_{i}" for i in ORIGINAL_LABELS],
                                   output_dict=True, zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    metrics = {
        "device": str(device), "best_epoch": best_epoch,
        "best_val_macro_f1": best_f1, "test_loss": test_loss,
        "test_accuracy": accuracy_score(y_true, y_pred),
        "test_macro_f1": f1_score(y_true, y_pred, average="macro", zero_division=0),
        "classification_report": report,
        "confusion_matrix_labels_0_to_4": cm.tolist(),
        "confusion_matrix_original_labels": ORIGINAL_LABELS,
        "excluded_class_6_normal_crops": class_6_rows,
        "train_crop_counts_by_original_label": {str(k): v for k, v in train_counts.items()},
        "split_crop_counts": {"train": len(train_rows), "val": len(val_rows), "test": len(test_rows)},
        "history": history,
    }
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    np.savetxt(out / "confusion_matrix.csv", cm, delimiter=",", fmt="%d")
    print("\nTest accuracy:", metrics["test_accuracy"])
    print("Test macro F1:", metrics["test_macro_f1"])
    print("Saved:", out / "best_resnet50.pt")
    print("Metrics:", out / "metrics.json")


if __name__ == "__main__":
    main()
