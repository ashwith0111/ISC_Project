"""Model architectures shared by training (ml/) and inference (backend), so both use identical definitions.

* ``cnn``      : small baseline CNN trained from scratch
* ``densenet`` : DenseNet121 transfer learning (ImageNet weights) with a 2-class head
"""
from __future__ import annotations

import torch
from torch import nn

CLASSES = ["NORMAL", "PNEUMONIA"]
IMG_SIZE = 224


class BaselineCNN(nn.Module):
    def __init__(self, num_classes: int = 2):
        super().__init__()

        def block(cin: int, cout: int) -> nn.Sequential:
            return nn.Sequential(
                nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
                nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
                nn.MaxPool2d(2),
            )

        self.features = nn.Sequential(block(3, 32), block(32, 64), block(64, 128), block(128, 256))
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Sequential(nn.Flatten(), nn.Dropout(0.4), nn.Linear(256, num_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(self.pool(self.features(x)))


def build_model(arch: str, pretrained: bool = False) -> nn.Module:
    if arch == "cnn":
        return BaselineCNN(len(CLASSES))
    if arch == "densenet":
        from torchvision.models import DenseNet121_Weights, densenet121

        m = densenet121(weights=DenseNet121_Weights.IMAGENET1K_V1 if pretrained else None)
        m.classifier = nn.Sequential(nn.Dropout(0.3), nn.Linear(m.classifier.in_features, len(CLASSES)))
        return m
    raise ValueError(f"Unknown architecture: {arch}")


def gradcam_target_layer(model: nn.Module, arch: str) -> nn.Module:
    """Last convolutional stage. For DenseNet we use denseblock4, because norm5's output is
    modified in place by the ReLU in DenseNet.forward and would break gradient hooks."""
    if arch == "densenet":
        return model.features.denseblock4
    if arch == "cnn":
        return model.features[-1]
    raise ValueError(arch)
