"""Upload validation: file type by magic bytes, decodability, size, and basic quality checks.

Accepted images are re-encoded to a canonical 8-bit grayscale PNG. This strips EXIF
and any other embedded metadata, which can hold personal data, and drops trailing
payloads.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.utils.errors import ValidationFailed

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
MIN_DIM = 224
MAX_DIM = 8192
Image.MAX_IMAGE_PIXELS = MAX_DIM * MAX_DIM  # decompression-bomb guard


@dataclass
class ValidatedImage:
    png_bytes: bytes
    content_type: str
    width: int
    height: int
    warnings: list[str] = field(default_factory=list)


def sniff_type(data: bytes) -> str | None:
    if data.startswith(PNG_MAGIC):
        return "image/png"
    if data.startswith(JPEG_MAGIC):
        return "image/jpeg"
    return None


def validate_xray(data: bytes, max_bytes: int) -> ValidatedImage:
    if not data:
        raise ValidationFailed("The uploaded file is empty")
    if len(data) > max_bytes:
        raise ValidationFailed(f"File exceeds the {max_bytes // (1024 * 1024)} MB limit")
    content_type = sniff_type(data)
    if content_type is None:
        raise ValidationFailed("Only PNG and JPEG images are accepted (file signature not recognised)")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValidationFailed("The image is corrupted or cannot be decoded") from exc

    img = ImageOps.exif_transpose(img)
    w, h = img.size
    if w < MIN_DIM or h < MIN_DIM:
        raise ValidationFailed(f"Image resolution too low ({w}x{h}); minimum is {MIN_DIM}x{MIN_DIM}")
    if w > MAX_DIM or h > MAX_DIM:
        raise ValidationFailed(f"Image resolution too high ({w}x{h}); maximum is {MAX_DIM}px per side")
    aspect = w / h
    if not 0.5 <= aspect <= 2.0:
        raise ValidationFailed(f"Unusual aspect ratio ({aspect:.2f}); expected a chest radiograph")

    warnings: list[str] = []
    rgb = np.asarray(img.convert("RGB"), dtype=np.int16)
    channel_spread = float(np.abs(rgb[..., 0] - rgb[..., 1]).mean() + np.abs(rgb[..., 1] - rgb[..., 2]).mean())
    if channel_spread > 30:
        warnings.append("Image contains significant colour; chest X-rays are normally greyscale")

    gray = img.convert("L")
    arr = np.asarray(gray, dtype=np.float32)
    std, mean = float(arr.std()), float(arr.mean())
    if std < 12:
        raise ValidationFailed("Image has almost no contrast (blank or uniform image)")
    if mean < 20 or mean > 235:
        warnings.append("Image is very dark or very bright; analysis quality may be reduced")
    if std < 30:
        warnings.append("Low contrast image; analysis quality may be reduced")
    # Blur check: variance of the Laplacian (on a downscaled copy)
    small = np.asarray(gray.resize((256, int(256 * h / w))), dtype=np.float32)
    lap = small[1:-1, 1:-1] * 4 - small[:-2, 1:-1] - small[2:, 1:-1] - small[1:-1, :-2] - small[1:-1, 2:]
    if float(lap.var()) < 15:
        warnings.append("Image appears blurry; analysis quality may be reduced")

    out = io.BytesIO()
    gray.save(out, format="PNG", optimize=True)
    return ValidatedImage(out.getvalue(), content_type, w, h, warnings)
