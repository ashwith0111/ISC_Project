"""Grad-CAM (Selvaraju et al., 2017) and heatmap rendering helpers."""
from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image


class GradCAM:
    def __init__(self, model, target_layer):
        self.model = model
        self.activations = None
        self.gradients = None
        self._handle = target_layer.register_forward_hook(self._forward_hook)

    def _forward_hook(self, _module, _inp, output):
        self.activations = output
        output.register_hook(self._save_grad)

    def _save_grad(self, grad):
        self.gradients = grad

    def remove(self) -> None:
        self._handle.remove()

    def __call__(self, x, class_idx: int | None = None):
        """Returns (logits, cam) where cam is an HxW float array in [0, 1] at input resolution."""
        import torch
        import torch.nn.functional as F

        self.model.zero_grad(set_to_none=True)
        with torch.enable_grad():
            logits = self.model(x)
            idx = int(logits.argmax(1).item()) if class_idx is None else class_idx
            logits[0, idx].backward()
        weights = self.gradients.mean(dim=(2, 3), keepdim=True)          # global-average-pooled gradients
        cam = F.relu((weights * self.activations).sum(dim=1, keepdim=True))
        cam = F.interpolate(cam, size=x.shape[-2:], mode="bilinear", align_corners=False)[0, 0]
        cam = cam - cam.min()
        cam = cam / (cam.max() + 1e-8)
        return logits.detach(), cam.detach().cpu().numpy()


def heatmap_rgba_png(cam: np.ndarray, out_size: tuple[int, int]) -> bytes:
    """Colour-mapped heatmap with alpha proportional to activation (for client-side overlay)."""
    cam_resized = cv2.resize(cam.astype(np.float32), out_size, interpolation=cv2.INTER_LINEAR)
    cam_u8 = np.uint8(np.clip(cam_resized, 0, 1) * 255)
    colored = cv2.cvtColor(cv2.applyColorMap(cam_u8, cv2.COLORMAP_JET), cv2.COLOR_BGR2RGB)
    alpha = np.uint8(np.clip(cam_resized * 1.15, 0, 1) * 255)
    rgba = np.dstack([colored, alpha])
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG")
    return buf.getvalue()


def overlay_png(base_png: bytes, heatmap_png: bytes, opacity: float = 0.45) -> bytes:
    """Composite the RGBA heatmap onto the greyscale X-ray."""
    base = Image.open(io.BytesIO(base_png)).convert("RGB")
    heat = Image.open(io.BytesIO(heatmap_png)).convert("RGBA").resize(base.size)
    r, g, b, a = heat.split()
    a = a.point(lambda v: int(v * opacity))
    base.paste(Image.merge("RGB", (r, g, b)), (0, 0), a)
    buf = io.BytesIO()
    base.save(buf, format="PNG")
    return buf.getvalue()
