"""PTB-XL 100 Hz diagnostic-superclass models and isolated development entry point.

New experiments require --development-only --output. They use train/validation
signals only, with source audits, patient/content separation and unpromoted
candidate bundles. Historical model/scoring helpers remain available.
"""

from __future__ import annotations

# CLI-only process isolation; library imports keep the caller's device policy.
if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
import copy
import csv
import json
import sys
from collections import Counter

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from ml_training.common import MODEL_CARDS, REPORTS, ROOT, Run, bootstrap_ci, checkpoint_ref, device, register_model, relative, set_seed
from ml_training.ptbxl import (  # noqa: F401  (re-exported for tests and callers)
    DATASET_DIR, LEADS, LICENSE, SUPERCLASSES, WfdbError, assert_patient_disjoint, dataset_version as ptbxl_dataset_version,
    load_metadata, publisher_checksums, read_header, read_record, used_files, verify_files,
)

sys.path.insert(0, str(ROOT / "backend"))
from app.services.evaluation_metrics import _auroc, _average_precision  # noqa: E402  (shared with the Validation Center)


class Block(nn.Module):
    def __init__(self, channels_in: int, channels_out: int, kernel: int, stride: int):
        super().__init__()
        self.body = nn.Sequential(
            nn.Conv1d(channels_in, channels_out, kernel, stride, kernel // 2, bias=False), nn.BatchNorm1d(channels_out), nn.ReLU(inplace=True),
            nn.Conv1d(channels_out, channels_out, kernel, 1, kernel // 2, bias=False), nn.BatchNorm1d(channels_out))
        self.shortcut = nn.Identity() if channels_in == channels_out and stride == 1 else nn.Sequential(
            nn.Conv1d(channels_in, channels_out, 1, stride, bias=False), nn.BatchNorm1d(channels_out))
        self.act = nn.ReLU(inplace=True)

    def forward(self, x):
        return self.act(self.body(x) + self.shortcut(x))


class ResNet1d(nn.Module):
    """Compact 1D residual network for 12 x 1000 inputs (10 s at 100 Hz)."""

    def __init__(self, classes: int, leads: int = 12):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv1d(leads, 64, 15, 2, 7, bias=False), nn.BatchNorm1d(64), nn.ReLU(inplace=True), nn.MaxPool1d(3, 2, 1))
        self.layers = nn.Sequential(Block(64, 64, 7, 1), Block(64, 128, 5, 2), Block(128, 128, 5, 1), Block(128, 256, 3, 2), Block(256, 256, 3, 1))
        self.head = nn.Sequential(nn.Dropout(0.3), nn.Linear(512, classes))

    def forward(self, x):
        features = self.layers(self.stem(x))
        return self.head(torch.cat([features.mean(-1), features.amax(-1)], dim=1))


@torch.no_grad()
def predict_logits(model, x: torch.Tensor, dev, batch: int = 256) -> np.ndarray:
    model.eval()
    out = []
    for start in range(0, len(x), batch):
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            out.append(model(x[start:start + batch].to(dev)).float().cpu())
    return torch.cat(out).numpy()


def macro_auroc(y: np.ndarray, score: np.ndarray) -> float | None:
    values = [_auroc(y[:, k], score[:, k]) for k in range(y.shape[1])]
    values = [value for value in values if value is not None]
    return float(np.mean(values)) if len(values) == y.shape[1] else None


def fit_platt(logits: np.ndarray, y: np.ndarray) -> list[tuple[float, float]]:
    params = []
    for k in range(y.shape[1]):
        a = torch.ones(1, requires_grad=True)
        b = torch.zeros(1, requires_grad=True)
        z, t = torch.tensor(logits[:, k]), torch.tensor(y[:, k], dtype=torch.float32)
        optimizer = torch.optim.LBFGS([a, b], lr=0.1, max_iter=200)

        def closure():
            optimizer.zero_grad()
            loss = nn.functional.binary_cross_entropy_with_logits(a * z + b, t)
            loss.backward()
            return loss

        optimizer.step(closure)
        params.append((float(a.item()), float(b.item())))
    return params


def apply_platt(logits: np.ndarray, params) -> np.ndarray:
    return np.stack([1 / (1 + np.exp(-(a * logits[:, k] + b))) for k, (a, b) in enumerate(params)], axis=1)


def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    total = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (p >= low) & (p < high if high < 1 else p <= high)
        if mask.any():
            total += mask.mean() * abs(p[mask].mean() - y[mask].mean())
    return float(total)


def best_f1_threshold(y: np.ndarray, p: np.ndarray) -> float:
    best, chosen = -1.0, 0.5
    for threshold in np.unique(np.round(p, 4)):
        predicted = p >= threshold
        tp = int((predicted & (y == 1)).sum())
        fp = int((predicted & (y == 0)).sum())
        fn = int((~predicted & (y == 1)).sum())
        f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
        if f1 > best:
            best, chosen = f1, float(threshold)
    return chosen


def binary_stats(y: np.ndarray, predicted: np.ndarray) -> dict:
    tp = int((predicted & (y == 1)).sum())
    fp = int((predicted & (y == 0)).sum())
    fn = int((~predicted & (y == 1)).sum())
    tn = int((~predicted & (y == 0)).sum())
    ratio = lambda num, den: num / den if den else None  # noqa: E731
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "sensitivity": ratio(tp, tp + fn), "specificity": ratio(tn, tn + fp),
            "ppv": ratio(tp, tp + fp), "f1": ratio(2 * tp, 2 * tp + fp + fn)}


def main(argv=None) -> int:
    """New experiments require isolated development outputs and protected test roles."""
    from ml_training.ecg_development import main as development_main
    return development_main(argv, paired_fusion=False)


if __name__ == "__main__":
    raise SystemExit(main())
