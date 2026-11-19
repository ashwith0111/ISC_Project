"""Generate SYNTHETIC chest-radiograph-like images for demonstrating the upload/encryption workflow.

These images are procedurally generated. They are not real patient data and not medical images,
so AI results on them mean nothing. Use real images from the Kaggle test split for meaningful results.
"""
from pathlib import Path

import cv2
import numpy as np

OUT = Path(__file__).resolve().parents[1] / "sample_data"


def synth(seed: int, opacity: bool) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = 768, 768
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.full((h, w), 175, np.float32)
    img -= 35 * np.exp(-((xx - w / 2) / (w * 0.55)) ** 2)          # soft tissue falloff
    for cx in (0.32, 0.68):                                          # lung fields (dark)
        lung = np.exp(-(((xx - w * cx) / (w * 0.14)) ** 2 + ((yy - h * 0.48) / (h * 0.27)) ** 2) ** 1.5)
        img -= 120 * lung
    img += 70 * np.exp(-((xx - w / 2) / (w * 0.06)) ** 2) * (yy > h * 0.12)   # mediastinum / spine
    for i in range(9):                                               # ribs
        y0 = h * (0.22 + i * 0.065)
        for side in (-1, 1):
            curve = y0 + 0.0009 * (xx - w / 2) ** 2 * 0.35
            band = np.exp(-((yy - curve) / 7) ** 2) * (side * (xx - w / 2) > 30) * (np.abs(xx - w / 2) < w * 0.42)
            img += 28 * band
    if opacity:                                                      # patchy consolidation-like opacity
        cx, cy = w * rng.choice([0.3, 0.7]), h * rng.uniform(0.5, 0.65)
        img += 55 * np.exp(-(((xx - cx) / (w * 0.08)) ** 2 + ((yy - cy) / (h * 0.07)) ** 2))
    img += rng.normal(0, 6, img.shape)
    img = cv2.GaussianBlur(img, (0, 0), 2.2)
    return np.clip(img, 0, 255).astype(np.uint8)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for i, op in enumerate([False, True, False]):
        p = OUT / f"synthetic_xray_{i + 1}.png"
        cv2.imwrite(str(p), synth(100 + i, op))
        print("[+]", p)
    (OUT / "README.md").write_text(encoding="utf-8", data=
        "# Sample data\n\nThe `synthetic_xray_*.png` files are **procedurally generated, synthetic** images made by "
        "`scripts/make_sample_images.py`. They are not real radiographs or patient data and exist only to "
        "demonstrate the upload → encryption → analysis → signed report workflow. AI output on them has no "
        "meaning.\n\nFor meaningful results, upload images from the Kaggle *Chest X-Ray Images (Pneumonia)* "
        "`test/` split (see `ml/dataset/README.md`).\n")


if __name__ == "__main__":
    main()
