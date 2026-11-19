"""Evaluate trained models on the independent TEST split and (optionally) promote one for the app.

    python ml/evaluation/evaluate.py --arch cnn densenet            # evaluate + compare
    python ml/evaluation/evaluate.py --arch cnn densenet --promote  # also install the chosen model

Promotion picks the model with the best VALIDATION F1 (from training). It never uses test
results for selection, so the reported test metrics remain an unbiased estimate.

Outputs: ml/evaluation/output/{arch}_metrics.json, {arch}_confusion_matrix.png, comparison.md
Promotion writes ml/models/best_model.pt (+ .sha256) and ml/models/model_card.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML / "training"))
sys.path.insert(0, str(ML.parent / "backend"))

from app.ai.model import CLASSES, build_model  # noqa: E402
from app.ai.preprocess import eval_transform  # noqa: E402
from preprocessing.dataset import DEFAULT_DATA_DIR, XrayDataset, check_layout, describe, scan_split  # noqa: E402
from train import MODELS_DIR, binary_metrics, predict  # noqa: E402

OUT = Path(os.environ.get("MEDSECURE_EVAL_DIR", ML / "evaluation" / "output"))


def verify_checksum(path: Path) -> None:
    sha_file = path.with_suffix(".pt.sha256")
    expected = sha_file.read_text().split()[0] if sha_file.exists() else None
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected != actual:
        raise SystemExit(f"[!] checksum mismatch for {path.name}; refusing to load")


def plot_confusion(cm: dict, title: str, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    m = np.array([[cm["tn"], cm["fp"]], [cm["fn"], cm["tp"]]])
    fig, ax = plt.subplots(figsize=(4.2, 3.8), dpi=140)
    ax.imshow(m, cmap="Blues")
    for (i, j), v in np.ndenumerate(m):
        ax.text(j, i, str(v), ha="center", va="center", color="white" if v > m.max() / 2 else "#0B2545", fontsize=13)
    ax.set_xticks([0, 1], CLASSES)
    ax.set_yticks([0, 1], CLASSES)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Actual")
    ax.set_title(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arch", nargs="+", choices=["cnn", "densenet"], default=["cnn", "densenet"])
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--promote", action="store_true")
    args = ap.parse_args()

    check_layout(args.data_dir)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    test = scan_split(args.data_dir, "test")
    print("[i]", describe("test", test))
    dl = DataLoader(XrayDataset(test, eval_transform()), batch_size=args.batch_size, num_workers=args.workers)
    OUT.mkdir(parents=True, exist_ok=True)

    results = {}
    for arch in args.arch:
        ckpt_path = MODELS_DIR / f"{arch}_best.pt"
        if not ckpt_path.exists():
            print(f"[!] {ckpt_path.name} not found; train it first")
            continue
        verify_checksum(ckpt_path)
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        model = build_model(arch).to(device)
        model.load_state_dict(ckpt["state_dict"])
        y_true, y_prob, _ = predict(model, dl, device)
        m = binary_metrics(y_true, y_prob)
        summary_path = MODELS_DIR / f"{arch}_train_summary.json"
        summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
        results[arch] = {"test": m, "val_f1": summary.get("best_val_f1"), "model_version": ckpt.get("model_version")}
        (OUT / f"{arch}_metrics.json").write_text(json.dumps(results[arch], indent=2))
        plot_confusion(m["confusion_matrix"], f"{arch.upper()} test confusion matrix", OUT / f"{arch}_confusion_matrix.png")
        print(f"[+] {arch:<9} acc={m['accuracy']:.3f} prec={m['precision']:.3f} rec/sens={m['recall']:.3f} "
              f"spec={m['specificity']:.3f} f1={m['f1']:.3f} auc={m['auroc']:.3f}  cm={m['confusion_matrix']}")

    if not results:
        raise SystemExit("[!] nothing evaluated")

    rows = ["| Metric | " + " | ".join(a.upper() for a in results) + " |",
            "|---|" + "---|" * len(results)]
    for k in ("accuracy", "precision", "recall", "sensitivity", "specificity", "f1", "auroc"):
        rows.append(f"| {k} | " + " | ".join(f"{results[a]['test'][k]:.4f}" for a in results) + " |")
    rows.append("| validation F1 (selection) | " + " | ".join(
        f"{results[a]['val_f1']:.4f}" if results[a]["val_f1"] is not None else "n/a" for a in results) + " |")
    md = (f"# Model comparison (independent test split, n={len(test)})\n\nGenerated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}. "
          "Threshold 0.5. The positive class is PNEUMONIA.\n\n" + "\n".join(rows) + "\n")
    (OUT / "comparison.md").write_text(md, encoding="utf-8")
    print("\n" + md)

    if args.promote:
        chosen = max(results, key=lambda a: results[a]["val_f1"] or -1)
        src = MODELS_DIR / f"{chosen}_best.pt"
        ckpt = torch.load(src, map_location="cpu", weights_only=True)
        ckpt["metrics"] = {"validation_f1": results[chosen]["val_f1"], "test": results[chosen]["test"]}
        dst = MODELS_DIR / "best_model.pt"
        torch.save(ckpt, dst)
        digest = hashlib.sha256(dst.read_bytes()).hexdigest()
        dst.with_suffix(".pt.sha256").write_text(f"{digest}  {dst.name}\n")
        card = {"model_version": ckpt["model_version"], "architecture": chosen, "classes": CLASSES,
                "selected_by": "best validation F1 (patient-aware split)", "test_metrics": results[chosen]["test"],
                "comparison": {a: results[a]["test"] for a in results}, "sha256": digest,
                "dataset": "Kaggle Chest X-Ray Images (Pneumonia), Kermany et al. 2018",
                "intended_use": "Academic demonstration only; not a medical device.",
                "promoted_at": datetime.now(timezone.utc).isoformat()}
        (MODELS_DIR / "model_card.json").write_text(json.dumps(card, indent=2))
        print(f"[+] promoted {chosen} -> {dst} (sha256 {digest[:16]}...). Restart the backend to load it.")


if __name__ == "__main__":
    main()
