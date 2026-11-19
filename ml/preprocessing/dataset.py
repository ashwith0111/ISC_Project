"""Dataset loading for the Kaggle "Chest X-Ray Images (Pneumonia)" dataset (Kermany et al.).

Expected layout (after extracting the Kaggle archive into ml/dataset/):
    ml/dataset/chest_xray/{train,val,test}/{NORMAL,PNEUMONIA}/*.jpeg

Leakage control
---------------
* The official ``val/`` split has only 16 images, so we build our validation set from
  ``train/ + val/``. The split is **patient-aware**: the patient ID is parsed from the file name
  (``person123_bacteria_45.jpeg`` -> P123, ``IM-0115-0001.jpeg`` -> N0115), and all of
  one patient's images go to the same side (StratifiedGroupKFold).
* ``test/`` is never used for training, model selection or threshold tuning. Only
  ml/evaluation/evaluate.py reads it.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))

from app.ai.model import CLASSES  # noqa: E402

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "dataset" / "chest_xray"
IMG_EXT = {".jpeg", ".jpg", ".png"}
_PNEU = re.compile(r"person(\d+)_", re.I)
_NORM2 = re.compile(r"NORMAL2-IM-(\d+)-", re.I)
_NORM = re.compile(r"IM-(\d+)-", re.I)


@dataclass(frozen=True)
class Sample:
    path: Path
    label: int
    patient: str


def patient_id(path: Path) -> str:
    n = path.name
    if m := _PNEU.search(n):
        return f"P{int(m.group(1))}"
    if m := _NORM2.search(n):
        return f"N2-{int(m.group(1))}"
    if m := _NORM.search(n):
        return f"N{int(m.group(1))}"
    return f"U-{path.stem}"  # unknown pattern: treat the file as its own patient


def scan_split(data_dir: Path, split: str) -> list[Sample]:
    out: list[Sample] = []
    for label, cls in enumerate(CLASSES):
        d = data_dir / split / cls
        if not d.exists():
            continue
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in IMG_EXT:
                out.append(Sample(p, label, f"{cls[0]}:{patient_id(p)}"))
    return out


def check_layout(data_dir: Path) -> None:
    missing = [f"{s}/{c}" for s in ("train", "test") for c in CLASSES if not (data_dir / s / c).exists()]
    if missing:
        raise SystemExit(
            f"Dataset not found or incomplete at {data_dir} (missing: {', '.join(missing)}).\n"
            "Download 'Chest X-Ray Images (Pneumonia)' from Kaggle and extract it so that "
            "ml/dataset/chest_xray/train/NORMAL exists. See ml/dataset/README.md."
        )


def patient_aware_split(data_dir: Path, val_fraction: float = 0.15, seed: int = 42):
    """Return (train_samples, val_samples) with no patient appearing in both."""
    from sklearn.model_selection import StratifiedGroupKFold

    pool = scan_split(data_dir, "train") + scan_split(data_dir, "val")
    n_splits = max(2, round(1 / val_fraction))
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    labels = [s.label for s in pool]
    groups = [s.patient for s in pool]
    train_idx, val_idx = next(sgkf.split(pool, labels, groups))
    train = [pool[i] for i in train_idx]
    val = [pool[i] for i in val_idx]
    overlap = {s.patient for s in train} & {s.patient for s in val}
    assert not overlap, f"patient leakage between train and val: {list(overlap)[:5]}"
    return train, val


def describe(name: str, samples: list[Sample]) -> str:
    c = Counter(s.label for s in samples)
    return (f"{name:<6} n={len(samples):>5}  NORMAL={c.get(0, 0):>5}  PNEUMONIA={c.get(1, 0):>5}  "
            f"patients={len({s.patient for s in samples})}")


class XrayDataset:
    """torch Dataset (duck-typed so this module imports without torch)."""

    def __init__(self, samples: list[Sample], transform):
        self.samples = samples
        self.transform = transform

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, i: int):
        from PIL import Image

        s = self.samples[i]
        with Image.open(s.path) as im:
            img = im.convert("L")
        return self.transform(img), s.label
