"""Model loading and inference.

When no trained weights are available, or the weights fail their integrity check, the
service runs in **DEMO MODE**. Demo outputs are deterministic placeholders derived from
the image hash, flagged ``is_demo=True`` everywhere (database, API, UI, PDF), and must
never be read as model predictions.

Model files are loaded with ``torch.load(weights_only=True)`` (no pickle code execution)
and only after their SHA-256 matches the ``.sha256`` file written by the training script.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from app.ai import gradcam as gc
from app.ai.preprocess import load_pil
from app.config import get_settings

log = logging.getLogger("medsecure.ai")
DEMO_VERSION = "DEMO"


@dataclass
class InferenceResult:
    label: str
    prob_pneumonia: float
    confidence: float
    is_uncertain: bool
    is_demo: bool
    model_version: str
    heatmap_png: bytes
    inference_ms: int


class ModelService:
    def __init__(self, model_path: Path, uncertainty_threshold: float):
        self.model_path = model_path
        self.threshold = uncertainty_threshold
        self._lock = threading.Lock()
        self.model = None
        self.arch = None
        self.device = "cpu"
        self.img_size = 224
        self.classes = ["NORMAL", "PNEUMONIA"]
        self.model_version = DEMO_VERSION
        self.metrics: dict | None = None
        self.reason = ""
        self._load()

    # ------------------------------------------------------------ loading
    @property
    def demo(self) -> bool:
        return self.model is None

    def _load(self) -> None:
        if not self.model_path.exists():
            self.reason = f"No trained model found at {self.model_path.name}; train one with ml/training/train.py"
            return
        checksum_file = self.model_path.with_suffix(self.model_path.suffix + ".sha256")
        if not checksum_file.exists():
            self.reason = "Model checksum file missing; refusing to load unverified weights"
            return
        expected = checksum_file.read_text().split()[0].strip().lower()
        actual = hashlib.sha256(self.model_path.read_bytes()).hexdigest()
        if expected != actual:
            self.reason = "Model file failed SHA-256 integrity check; refusing to load"
            log.error(self.reason)
            return
        try:
            import torch

            from app.ai.model import build_model, gradcam_target_layer

            ckpt = torch.load(self.model_path, map_location="cpu", weights_only=True)
            self.arch = ckpt["arch"]
            model = build_model(self.arch, pretrained=False)
            model.load_state_dict(ckpt["state_dict"])
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            model.to(self.device).eval()
            self.model = model
            self.img_size = int(ckpt.get("img_size", 224))
            self.classes = list(ckpt.get("classes", self.classes))
            self.model_version = str(ckpt.get("model_version", f"{self.arch}-unknown"))
            self.metrics = ckpt.get("metrics")
            self._target_layer = gradcam_target_layer(model, self.arch)
            self.reason = "Trained model loaded and checksum verified"
            log.info("Loaded model %s on %s", self.model_version, self.device)
        except ImportError:
            self.reason = "PyTorch is not installed; running in demo mode"
        except Exception as exc:  # corrupt checkpoint, architecture mismatch...
            self.model = None
            self.reason = f"Model could not be loaded ({type(exc).__name__}); running in demo mode"
            log.exception("Model load failed")

    def status(self) -> dict:
        card = None
        card_path = self.model_path.parent / "model_card.json"
        if card_path.exists():
            try:
                card = json.loads(card_path.read_text())
            except json.JSONDecodeError:
                card = None
        return {
            "mode": "demo" if self.demo else "model",
            "model_version": self.model_version,
            "architecture": self.arch,
            "device": self.device,
            "reason": self.reason,
            "uncertainty_threshold": self.threshold,
            "metrics": self.metrics or (card or {}).get("test_metrics"),
            "model_card": card,
        }

    # ------------------------------------------------------------ inference
    def predict(self, png_bytes: bytes) -> InferenceResult:
        img = load_pil(png_bytes)
        start = time.perf_counter()
        if self.demo:
            prob, cam = self._demo(png_bytes, img)
        else:
            prob, cam = self._real(img)
        ms = int((time.perf_counter() - start) * 1000)
        label = "PNEUMONIA" if prob >= 0.5 else "NORMAL"
        confidence = prob if prob >= 0.5 else 1 - prob
        heat = gc.heatmap_rgba_png(cam, img.size)
        return InferenceResult(
            label=label, prob_pneumonia=round(prob, 4), confidence=round(confidence, 4),
            is_uncertain=confidence < self.threshold, is_demo=self.demo,
            model_version=self.model_version, heatmap_png=heat, inference_ms=ms,
        )

    def _real(self, img: Image.Image) -> tuple[float, np.ndarray]:
        import torch

        from app.ai.preprocess import eval_transform

        x = eval_transform(self.img_size)(img).unsqueeze(0).to(self.device)
        with self._lock:
            cam_engine = gc.GradCAM(self.model, self._target_layer)
            try:
                pneu_idx = self.classes.index("PNEUMONIA")
                logits, cam = cam_engine(x, class_idx=None)  # explains the predicted class
                prob = float(torch.softmax(logits, dim=1)[0, pneu_idx].item())
            finally:
                cam_engine.remove()
        return prob, cam

    @staticmethod
    def _demo(png_bytes: bytes, img: Image.Image) -> tuple[float, np.ndarray]:
        """Deterministic placeholder, NOT a model output."""
        h = hashlib.sha256(png_bytes).digest()
        prob = 0.05 + 0.90 * (int.from_bytes(h[:4], "big") / 0xFFFFFFFF)
        g = np.asarray(img.resize((224, 224)), dtype=np.float32) / 255.0
        cam = cv2.GaussianBlur(1.0 - g, (0, 0), 18)
        yy, xx = np.mgrid[0:224, 0:224]
        cam *= np.exp(-(((xx - 112) / 80) ** 2 + ((yy - 120) / 90) ** 2))
        cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)
        return prob, cam


_service: ModelService | None = None
_service_lock = threading.Lock()


def get_model_service() -> ModelService:
    global _service
    with _service_lock:
        if _service is None:
            s = get_settings()
            _service = ModelService(s.model_path, s.uncertainty_threshold)
        return _service


def reload_model_service() -> ModelService:
    global _service
    with _service_lock:
        _service = None
    return get_model_service()


def png_size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as im:
        return im.size
