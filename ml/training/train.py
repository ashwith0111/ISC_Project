"""Train the baseline CNN or DenseNet121 pneumonia classifier.

    python ml/training/train.py --arch cnn
    python ml/training/train.py --arch densenet
    python ml/training/train.py --arch densenet --epochs 1 --limit 64     # smoke test

Model selection uses the patient-aware VALIDATION split only (best validation F1).
The test split is never read here. Outputs (ml/models/):
    {arch}_best.pt            checkpoint (state_dict + metadata, loadable with weights_only=True)
    {arch}_best.pt.sha256     SHA-256 checksum (the backend refuses weights that don't match)
    {arch}_train_summary.json training history + validation metrics
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "backend"))

from app.ai.model import CLASSES, IMG_SIZE, build_model  # noqa: E402
from app.ai.preprocess import eval_transform, train_transform  # noqa: E402
from preprocessing.dataset import (  # noqa: E402
    DEFAULT_DATA_DIR,
    XrayDataset,
    check_layout,
    describe,
    patient_aware_split,
)

MODELS_DIR = Path(os.environ.get("MEDSECURE_MODELS_DIR", ML / "models"))  # override for smoke tests


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def binary_metrics(y_true: np.ndarray, y_prob: np.ndarray, threshold: float = 0.5) -> dict:
    from sklearn.metrics import confusion_matrix, roc_auc_score

    y_pred = (y_prob >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    specificity = tn / (tn + fp) if tn + fp else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    try:
        auc = roc_auc_score(y_true, y_prob)
    except ValueError:
        auc = float("nan")
    return {"accuracy": float((tp + tn) / len(y_true)), "precision": float(precision), "recall": float(recall),
            "sensitivity": float(recall), "specificity": float(specificity), "f1": float(f1), "auroc": float(auc),
            "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)}}


@torch.no_grad()
def predict(model, loader, device) -> tuple[np.ndarray, np.ndarray, float]:
    model.eval()
    probs, labels, loss_sum, n = [], [], 0.0, 0
    ce = nn.CrossEntropyLoss(reduction="sum")
    for x, y in loader:
        x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
        with torch.autocast(device_type=device.type, enabled=device.type == "cuda"):
            logits = model(x)
        loss_sum += ce(logits.float(), y).item()
        n += y.numel()
        probs.append(torch.softmax(logits.float(), 1)[:, 1].cpu().numpy())
        labels.append(y.cpu().numpy())
    return np.concatenate(labels), np.concatenate(probs), loss_sum / max(n, 1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arch", choices=["cnn", "densenet"], required=True)
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--epochs", type=int, default=None, help="default: 25 (cnn) / 12 (densenet)")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--lr", type=float, default=None, help="default: 1e-3 (cnn) / 1e-4 (densenet)")
    ap.add_argument("--weight-decay", type=float, default=1e-4)
    ap.add_argument("--patience", type=int, default=5, help="early-stopping patience (epochs)")
    ap.add_argument("--freeze-epochs", type=int, default=1, help="densenet: epochs training only the head")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0, help="use only N train/val samples (smoke test)")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    epochs = args.epochs or (25 if args.arch == "cnn" else 12)
    lr = args.lr or (1e-3 if args.arch == "cnn" else 1e-4)
    set_seed(args.seed)
    check_layout(args.data_dir)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[i] device={device}{' (' + torch.cuda.get_device_name(0) + ')' if device.type == 'cuda' else ''}")

    train_s, val_s = patient_aware_split(args.data_dir, seed=args.seed)
    if args.limit:
        rng = random.Random(args.seed)
        train_s, val_s = rng.sample(train_s, min(args.limit, len(train_s))), rng.sample(val_s, min(args.limit, len(val_s)))
    print("[i]", describe("train", train_s))
    print("[i]", describe("val", val_s))

    train_ds = XrayDataset(train_s, train_transform(IMG_SIZE))
    val_ds = XrayDataset(val_s, eval_transform(IMG_SIZE))
    pin = device.type == "cuda"
    train_dl = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=args.workers,
                          pin_memory=pin, persistent_workers=args.workers > 0)
    val_dl = DataLoader(val_ds, batch_size=args.batch_size * 2, shuffle=False, num_workers=args.workers,
                        pin_memory=pin, persistent_workers=args.workers > 0)

    # Class-weighted loss to counter the ~3:1 PNEUMONIA:NORMAL imbalance
    counts = np.bincount([s.label for s in train_s], minlength=2).astype(np.float32)
    weights = torch.tensor(counts.sum() / (2 * np.maximum(counts, 1)), dtype=torch.float32, device=device)
    print(f"[i] class weights: {dict(zip(CLASSES, weights.tolist()))}")
    criterion = nn.CrossEntropyLoss(weight=weights)

    model = build_model(args.arch, pretrained=args.arch == "densenet").to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    ckpt_path = MODELS_DIR / f"{args.arch}_best.pt"
    best_f1, best_epoch, bad_epochs, history = -1.0, 0, 0, []
    version = f"{args.arch}-{datetime.now(timezone.utc):%Y%m%d-%H%M}"

    for epoch in range(1, epochs + 1):
        frozen = args.arch == "densenet" and epoch <= args.freeze_epochs
        for name, p in model.named_parameters():
            p.requires_grad = (not frozen) or name.startswith("classifier")
        model.train()
        t0, run_loss, seen = time.time(), 0.0, 0
        for x, y in train_dl:
            x, y = x.to(device, non_blocking=True), y.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type=device.type, enabled=device.type == "cuda"):
                loss = criterion(model(x), y)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            run_loss += loss.item() * y.size(0)
            seen += y.size(0)
        scheduler.step()

        y_true, y_prob, val_loss = predict(model, val_dl, device)
        m = binary_metrics(y_true, y_prob)
        history.append({"epoch": epoch, "train_loss": run_loss / max(seen, 1), "val_loss": val_loss, **{
            k: v for k, v in m.items() if k != "confusion_matrix"}})
        print(f"[{epoch:02d}/{epochs}] train_loss={run_loss / max(seen, 1):.4f} val_loss={val_loss:.4f} "
              f"val_acc={m['accuracy']:.3f} val_f1={m['f1']:.3f} val_auc={m['auroc']:.3f} "
              f"sens={m['sensitivity']:.3f} spec={m['specificity']:.3f} {'(head only) ' if frozen else ''}"
              f"{time.time() - t0:.0f}s")

        if m["f1"] > best_f1:
            best_f1, best_epoch, bad_epochs = m["f1"], epoch, 0
            torch.save({"arch": args.arch, "state_dict": model.state_dict(), "classes": CLASSES, "img_size": IMG_SIZE,
                        "model_version": version, "metrics": {"validation": m}, "trained_at":
                        datetime.now(timezone.utc).isoformat(), "epoch": epoch}, ckpt_path)
        else:
            bad_epochs += 1
            if bad_epochs >= args.patience:
                print(f"[i] early stopping (no val F1 improvement for {args.patience} epochs)")
                break

    digest = hashlib.sha256(ckpt_path.read_bytes()).hexdigest()
    ckpt_path.with_suffix(".pt.sha256").write_text(f"{digest}  {ckpt_path.name}\n")
    best_val = next(h for h in history if h["epoch"] == best_epoch)
    summary = {"arch": args.arch, "model_version": version, "best_epoch": best_epoch, "best_val_f1": best_f1,
               "best_val_metrics": best_val, "history": history, "train": describe("train", train_s),
               "val": describe("val", val_s), "hyperparameters": {"epochs": epochs, "lr": lr, "batch_size":
               args.batch_size, "weight_decay": args.weight_decay, "seed": args.seed, "limit": args.limit},
               "checkpoint": ckpt_path.name, "sha256": digest}
    (MODELS_DIR / f"{args.arch}_train_summary.json").write_text(json.dumps(summary, indent=2))
    print(f"[+] best epoch {best_epoch} (val F1 {best_f1:.4f}) saved to {ckpt_path}")
    print(f"[+] sha256 {digest}")
    print("[>] next: python ml/evaluation/evaluate.py --arch cnn densenet --promote")


if __name__ == "__main__":
    main()
