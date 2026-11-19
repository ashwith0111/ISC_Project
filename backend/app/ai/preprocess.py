"""Image preprocessing shared by training and inference."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def eval_transform(img_size: int = 224):
    from torchvision import transforms as T

    return T.Compose([
        T.Grayscale(num_output_channels=3),
        T.Resize((img_size, img_size)),
        T.ToTensor(),
        T.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])


def train_transform(img_size: int = 224):
    from torchvision import transforms as T

    return T.Compose([
        T.Grayscale(num_output_channels=3),
        T.Resize((int(img_size * 1.1), int(img_size * 1.1))),
        T.RandomResizedCrop(img_size, scale=(0.85, 1.0), ratio=(0.9, 1.1)),
        T.RandomRotation(10),
        T.RandomAffine(degrees=0, translate=(0.05, 0.05)),
        T.ColorJitter(brightness=0.2, contrast=0.2),
        T.ToTensor(),
        T.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])


def load_pil(png_bytes: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(png_bytes))
    img.load()
    return img.convert("L")


def display_rgb(img: Image.Image, img_size: int = 224) -> np.ndarray:
    """uint8 RGB array at model resolution, used as the Grad-CAM overlay background."""
    return np.asarray(img.convert("RGB").resize((img_size, img_size)), dtype=np.uint8)
