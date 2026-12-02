"""PTB-XL ECG/demographic architectures and isolated paired development entry point.

New experiments require --development-only --output. Both arms share initial ECG
encoder tensors, epoch data orders and augmentation seeds. Test signals do not
enter fitting, calibration, threshold selection or comparative model metrics.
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

from ml_training.common import MODEL_CARDS, REPORTS, ROOT, Run, bootstrap_ci, checkpoint_ref, device, relative, set_seed
from ml_training.ecg import ResNet1d, apply_platt, best_f1_threshold, binary_stats, fit_platt, macro_auroc
from ml_training.ptbxl import (
    DATASET_DIR, LEADS, LICENSE, SUPERCLASSES, assert_patient_disjoint, dataset_version as ptbxl_dataset_version,
    load_metadata, publisher_checksums, read_record, used_files, verify_files,
)

sys.path.insert(0, str(ROOT / "backend"))
from app.services.ecg_inference import demographic_vector  # noqa: E402  (the served encoding)
from app.services.evaluation_metrics import _auroc, _average_precision  # noqa: E402


class FusionNet(nn.Module):
    """ECG features (mean and max pooled, 512) joined with a 16-unit age/sex embedding."""

    def __init__(self, classes: int, leads: int = 12, demographic_features: int = 4):
        super().__init__()
        base = ResNet1d(classes, leads)
        self.stem, self.layers = base.stem, base.layers
        self.demographics = nn.Sequential(nn.Linear(demographic_features, 16), nn.ReLU(inplace=True))
        self.head = nn.Sequential(nn.Dropout(0.3), nn.Linear(512 + 16, classes))

    def forward(self, x, demographics):
        features = self.layers(self.stem(x))
        pooled = torch.cat([features.mean(-1), features.amax(-1)], dim=1)
        return self.head(torch.cat([pooled, self.demographics(demographics)], dim=1))


def demographics_by_ecg() -> dict[int, dict]:
    values = {}
    with (DATASET_DIR / "ptbxl_database.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            age = row.get("age", "").strip()
            sex = row.get("sex", "").strip()
            values[int(row["ecg_id"])] = {"age_years": float(age) if age else None,
                                          "sex": {"0": "M", "0.0": "M", "1": "F", "1.0": "F"}.get(sex)}
    return values


@torch.no_grad()
def logits_of(model, x, demographics, dev, batch: int = 256) -> np.ndarray:
    model.eval()
    out = []
    for start in range(0, len(x), batch):
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            chunk = x[start:start + batch].to(dev)
            result = model(chunk) if demographics is None else model(chunk, demographics[start:start + batch].to(dev))
        out.append(result.float().cpu())
    return torch.cat(out).numpy()


def train_arm(arm: str, parts: dict, args, dev, run: Run):
    set_seed(args.seed)
    model = (FusionNet(len(SUPERCLASSES)) if arm == "fusion" else ResNet1d(len(SUPERCLASSES))).to(dev)
    x, d, y = parts["train"]
    loader = DataLoader(TensorDataset(x, d, torch.from_numpy(y)), batch_size=args.batch_size, shuffle=True,
                        generator=torch.Generator().manual_seed(args.seed), drop_last=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, epochs=args.epochs, steps_per_epoch=len(loader))
    criterion = nn.BCEWithLogitsLoss()
    best_state, best_auroc, best_epoch = None, -1.0, 0
    noise = torch.Generator(device=dev).manual_seed(args.seed)
    for epoch in range(1, args.epochs + 1):
        model.train()
        running = 0.0
        for xb, db, yb in loader:
            xb, db, yb = xb.to(dev), db.to(dev), yb.to(dev)
            scale = torch.empty(xb.shape[0], 1, 1, device=dev).uniform_(0.9, 1.1, generator=noise)
            xb = xb * scale + 0.01 * torch.randn(xb.shape, device=dev, generator=noise)
            with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                output = model(xb, db) if arm == "fusion" else model(xb)
                loss = criterion(output.float(), yb)
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            optimizer.step()
            scheduler.step()
            running += float(loss)
        val_auroc = macro_auroc(parts["val"][2], logits_of(model, parts["val"][0], parts["val"][1] if arm == "fusion" else None, dev))
        run.log(arm=arm, epoch=epoch, train_loss=round(running / len(loader), 4), val_macro_auroc=round(val_auroc, 4))
        if val_auroc > best_auroc:
            best_state, best_auroc, best_epoch = copy.deepcopy({k: v.cpu() for k, v in model.state_dict().items()}), val_auroc, epoch
    model.load_state_dict(best_state)
    return model, best_state, best_auroc, best_epoch


def evaluate_arm(model, arm: str, parts: dict, dev) -> dict:
    use = (lambda name: parts[name][1]) if arm == "fusion" else (lambda name: None)
    val_logits = logits_of(model, parts["val"][0], use("val"), dev)
    platt = fit_platt(val_logits, parts["val"][2])
    val_probability = apply_platt(val_logits, platt)
    thresholds = [best_f1_threshold(parts["val"][2][:, k], val_probability[:, k]) for k in range(len(SUPERCLASSES))]
    probability = apply_platt(logits_of(model, parts["test"][0], use("test"), dev), platt)
    return {"platt": platt, "thresholds": thresholds, "probability": probability}


def main(argv=None) -> int:
    """New experiments require isolated development outputs and protected test roles."""
    from ml_training.ecg_development import main as development_main
    return development_main(argv, paired_fusion=True)


if __name__ == "__main__":
    raise SystemExit(main())
