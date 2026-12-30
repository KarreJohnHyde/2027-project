"""U-Net decoder over an ImageNet-pretrained ResNet-18 or ResNet-34 encoder for 2-D segmentation.

Published polyp-segmentation work shows pretrained encoders clearly beat U-Nets trained from scratch on small datasets
such as Kvasir-SEG (about 900 training images). The encoder weights come only from the local torch cache, are
verified against torchvision's published hash prefix, and are never downloaded here.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F
from torchvision import models

ARCH_NAME = "ml_training.pretrained_unet.ResNetUNet"
RESNET18_FILE = "resnet18-f37072fd.pth"  # torchvision IMAGENET1K_V1; the suffix is the sha256 prefix
ENCODER_FILES = {"resnet18": RESNET18_FILE, "resnet34": "resnet34-b627a593.pth"}
ENCODERS = {"resnet18": models.resnet18, "resnet34": models.resnet34}


def imagenet_resnet18_path() -> Path:
    return Path(torch.hub.get_dir()) / "checkpoints" / RESNET18_FILE


def verified_imagenet_resnet18() -> tuple[Path, str]:
    return verified_imagenet_encoder("resnet18")


def verified_imagenet_encoder(encoder: str) -> tuple[Path, str]:
    """The encoder's torchvision ImageNet file from the local cache, checked against the hash prefix in its name."""
    name = ENCODER_FILES[encoder]
    path = Path(torch.hub.get_dir()) / "checkpoints" / name
    tag = encoder.upper()
    if not path.is_file():
        raise FileNotFoundError(f"IMAGENET_{tag}_NOT_IN_LOCAL_CACHE")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not digest.startswith(name.split("-")[1].split(".")[0]):
        raise ValueError(f"IMAGENET_{tag}_HASH_MISMATCH")
    return path, digest


def conv_block(channels_in: int, channels_out: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(channels_in, channels_out, 3, padding=1, bias=False), nn.BatchNorm2d(channels_out), nn.ReLU(inplace=True),
                         nn.Conv2d(channels_out, channels_out, 3, padding=1, bias=False), nn.BatchNorm2d(channels_out), nn.ReLU(inplace=True))


class Up(nn.Module):
    def __init__(self, channels_in: int, channels_skip: int, channels_out: int):
        super().__init__()
        self.block = conv_block(channels_in + channels_skip, channels_out)

    def forward(self, x: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
        x = F.interpolate(x, size=skip.shape[-2:], mode="bilinear", align_corners=False)
        return self.block(torch.cat([x, skip], dim=1))


class ResNetUNet(nn.Module):
    """Input (B, 1 or 3, H, W) with H and W divisible by 32; output logits (B, out_channels, H, W)."""

    def __init__(self, in_channels: int, out_channels: int, *, pretrained: bool = True, encoder: str = "resnet18"):
        super().__init__()
        if in_channels not in (1, 3):
            raise ValueError("ONE_OR_THREE_INPUT_CHANNELS_REQUIRED")
        if encoder not in ENCODERS:
            raise ValueError("UNSUPPORTED_RESNET_ENCODER:" + encoder)
        self.encoder_name = encoder
        backbone = ENCODERS[encoder](weights=None)
        self.encoder_source = {"weights": "random"}
        if pretrained:
            path, digest = verified_imagenet_resnet18() if encoder == "resnet18" else verified_imagenet_encoder(encoder)
            backbone.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
            label = {"resnet18": "ResNet-18", "resnet34": "ResNet-34"}[encoder]
            self.encoder_source = {"weights": f"torchvision {label} IMAGENET1K_V1 (local cache)", "sha256": digest}
        self.in_channels = in_channels
        self.stem = nn.Sequential(backbone.conv1, backbone.bn1, backbone.relu)  # 64 channels, 1/2
        self.pool = backbone.maxpool  # 1/4
        self.layer1, self.layer2, self.layer3, self.layer4 = backbone.layer1, backbone.layer2, backbone.layer3, backbone.layer4
        self.up4, self.up3, self.up2, self.up1 = Up(512, 256, 256), Up(256, 128, 128), Up(128, 64, 64), Up(64, 64, 64)
        self.head = nn.Sequential(conv_block(64, 32), nn.Conv2d(32, out_channels, kernel_size=1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        size = x.shape[-2:]
        if self.in_channels == 1:
            x = x.repeat(1, 3, 1, 1)
        s0 = self.stem(x)
        s1 = self.layer1(self.pool(s0))
        s2 = self.layer2(s1)
        s3 = self.layer3(s2)
        s4 = self.layer4(s3)
        d = self.up1(self.up2(self.up3(self.up4(s4, s3), s2), s1), s0)
        return self.head(F.interpolate(d, size=size, mode="bilinear", align_corners=False))
