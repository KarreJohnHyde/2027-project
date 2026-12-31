"""Pieces for the V9 2-D segmentation protocols (HC18 fetal head): a ConvNeXt-Tiny U-Net++, a boundary loss and
row oversampling.

* ConvNeXtUNetPP: torchvision ConvNeXt-Tiny encoder (ImageNet weights from the local cache only, hash-checked) with a
  nested U-Net++ decoder over its four stages (strides 4, 8, 16, 32) and a stride-2 stem skip.
* boundary_loss: Kervadec et al. (2019) boundary loss for the foreground class: the mean of the predicted foreground
  probability times the ground truth's signed distance map (negative inside, positive outside), scaled by the image
  diagonal so it is resolution independent. It is added to Dice-CE with a weight, never used alone.
* oversample_weights: per-row sampling weights that make rows below a threshold of a manifest column more frequent
  (the HC18 protocol's small-head arm).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage
from torch import nn
from torch.nn import functional as F
from torchvision import models

ARCH_NAME = "ml_training.v9_segmentation.ConvNeXtUNetPP"
CONVNEXT_TINY_FILE = "convnext_tiny-983f1562.pth"


def verified_convnext_tiny() -> tuple[Path, str]:
    path = Path(torch.hub.get_dir()) / "checkpoints" / CONVNEXT_TINY_FILE
    if not path.is_file(): raise FileNotFoundError("IMAGENET_CONVNEXT_TINY_NOT_IN_LOCAL_CACHE")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not digest.startswith(CONVNEXT_TINY_FILE.split("-")[1].split(".")[0]): raise ValueError("IMAGENET_CONVNEXT_TINY_HASH_MISMATCH")
    return path, digest


def block(channels_in: int, channels_out: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(channels_in, channels_out, 3, padding=1, bias=False), nn.BatchNorm2d(channels_out), nn.ReLU(inplace=True),
                         nn.Conv2d(channels_out, channels_out, 3, padding=1, bias=False), nn.BatchNorm2d(channels_out), nn.ReLU(inplace=True))


class ConvNeXtUNetPP(nn.Module):
    """Input (B, 1 or 3, H, W), H and W divisible by 32; output logits (B, out_channels, H, W)."""

    widths = (96, 192, 384, 768)

    def __init__(self, in_channels: int, out_channels: int, *, pretrained: bool = True, decoder=(32, 64, 128, 256)):
        super().__init__()
        if in_channels not in (1, 3): raise ValueError("ONE_OR_THREE_INPUT_CHANNELS_REQUIRED")
        backbone = models.convnext_tiny(weights=None)
        self.encoder_source = {"weights": "random"}
        if pretrained:
            path, digest = verified_convnext_tiny()
            backbone.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
            self.encoder_source = {"weights": "torchvision ConvNeXt-Tiny IMAGENET1K_V1 (local cache)", "sha256": digest}
        self.in_channels = in_channels
        features = backbone.features  # [stem, stage1, down, stage2, down, stage3, down, stage4]
        self.stages = nn.ModuleList([nn.Sequential(features[0], features[1]), nn.Sequential(features[2], features[3]),
                                     nn.Sequential(features[4], features[5]), nn.Sequential(features[6], features[7])])
        self.stem_skip = block(3, decoder[0])  # stride-2 detail the ConvNeXt stem (stride 4) skips
        self.reduce = nn.ModuleList([nn.Conv2d(w, d, 1) for w, d in zip(self.widths, decoder)])
        # U-Net++ nodes x[i][j]: level i (0 = stride 4), j = number of upsampled inputs merged.
        self.nodes = nn.ModuleDict()
        for j in range(1, 4):
            for i in range(0, 4 - j):
                self.nodes[f"{i}_{j}"] = block(decoder[i] * j + decoder[i + 1], decoder[i])
        self.final = block(decoder[0] * 2, decoder[0])
        self.head = nn.Conv2d(decoder[0], out_channels, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        size = x.shape[-2:]
        if self.in_channels == 1: x = x.repeat(1, 3, 1, 1)
        half = self.stem_skip(F.avg_pool2d(x, 2))
        grid = [[None] * 4 for _ in range(4)]
        y = x
        for i, stage in enumerate(self.stages):
            y = stage(y); grid[i][0] = self.reduce[i](y)
        for j in range(1, 4):
            for i in range(0, 4 - j):
                up = F.interpolate(grid[i + 1][j - 1], size=grid[i][0].shape[-2:], mode="bilinear", align_corners=False)
                grid[i][j] = self.nodes[f"{i}_{j}"](torch.cat([*grid[i][:j], up], dim=1))
        top = F.interpolate(grid[0][3], size=half.shape[-2:], mode="bilinear", align_corners=False)
        out = self.final(torch.cat([top, half], dim=1))
        return self.head(F.interpolate(out, size=size, mode="bilinear", align_corners=False))


def signed_distance(mask: np.ndarray) -> np.ndarray:
    """Signed Euclidean distance to the foreground boundary: negative inside, positive outside, zero without foreground."""
    foreground = mask.astype(bool)
    if not foreground.any() or foreground.all(): return np.zeros(mask.shape, dtype=np.float32)
    outside = ndimage.distance_transform_edt(~foreground)
    inside = ndimage.distance_transform_edt(foreground)
    return (outside - (inside - 1) * foreground).astype(np.float32)


def boundary_loss(logits: torch.Tensor, masks: torch.Tensor, foreground: int = 1) -> torch.Tensor:
    """logits (B, C, H, W), masks (B, 1, H, W) of class indices; foreground probability times the signed distance."""
    labels = (masks[:, 0] == foreground).detach().cpu().numpy()
    diagonal = float(np.hypot(*labels.shape[-2:]))
    distance = torch.from_numpy(np.stack([signed_distance(m) for m in labels]) / diagonal).to(logits.device)
    probability = torch.softmax(logits.float(), dim=1)[:, foreground]
    return (probability * distance).mean()


def oversample_weights(rows: list[dict], column: str, below: float, factor: float) -> list[float]:
    weights = []
    for row in rows:
        if row.get(column) in (None, ""): raise ValueError("OVERSAMPLE_COLUMN_MISSING:" + column)
        weights.append(factor if float(row[column]) < below else 1.0)
    return weights
