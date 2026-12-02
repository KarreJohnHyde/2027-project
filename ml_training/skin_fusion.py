"""Patient-separated PAD-UFES-20 image and image/tabular research baselines.

Frozen ImageNet ResNet18 features + train-only standardized linear heads. Select
regularization and fit temperature on validation only; freeze before test. No
patient identifier, biopsy indicator or diagnosis is an input feature.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from torch import nn
from torchvision import models

from ml_training.common import ROOT, sha256_file
from ml_training.classify import balanced_accuracy, expected_calibration_error, fit_temperature, macro_f1, softmax, transforms_for

sys.path.insert(0, str(ROOT / "backend"))
from app.services import skin_metadata

SOURCE = ROOT / "_derived/datasets/multimodal/pad-ufes-20/samples.jsonl"
OUT = ROOT / "_derived/datasets/pad-clinical-image"
CACHE = ROOT / "artifacts/research_skin"
CLASS_NAMES = {"ACK": "actinic_keratosis", "BCC": "basal_cell_carcinoma", "MEL": "melanoma",
               "NEV": "nevus", "SCC": "squamous_cell_carcinoma", "SEK": "seborrheic_keratosis"}
PREPROCESSING = "rgb-resize114-centercrop-imagenetnorm-v1"
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]


def load_rows():
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) != 2298 or any(row["label"] not in CLASS_NAMES for row in rows):
        raise ValueError("Unexpected PAD cohort or labels")
    for key in ("patient_id", "image_sha256"):
        assignments = {}
        for row in rows:
            assignments.setdefault(row[key], set()).add(row["split"])
        if any(len(splits) != 1 for splits in assignments.values()):
            raise ValueError(f"Cross-split leakage in {key}")
    return rows


def extract_features(rows, encoder, device, transform, cache_key, *, cache_dir):
    path = Path(cache_dir) / "features.npz"
    if path.exists():
        with np.load(path, allow_pickle=False) as stored:
            if str(stored["cache_key"]) == cache_key:
                values = stored["features"]
                if values.shape == (len(rows), 512) and np.isfinite(values).all():
                    return values
    output = []
    for start in range(0, len(rows), 32):
        images = []
        for row in rows[start:start + 32]:
            source = Path(row["image_path"])
            if sha256_file(source) != row["image_sha256"]:
                raise ValueError("Source image no longer matches prepared manifest")
            with Image.open(source) as image:
                images.append(transform(image.convert("RGB")))
        with torch.inference_mode(), torch.autocast(device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
            features = encoder(torch.stack(images).to(device)).float().cpu().numpy()
        output.append(features)
        if start % 320 == 0:
            print(f"Frozen image features {min(start + 32, len(rows))}/{len(rows)}", flush=True)
    values = np.concatenate(output)
    if values.shape != (len(rows), 512) or not np.isfinite(values).all():
        raise ValueError("Invalid image feature matrix")
    np.savez_compressed(path, features=values, cache_key=np.array(cache_key))
    return values


def fit_head(matrix, labels, split):
    train, val = split["train"], split["val"]
    scaler = StandardScaler().fit(matrix[train])
    scaled = scaler.transform(matrix)
    candidates = []
    for regularization in (0.01, 0.1, 1.0):
        model = LogisticRegression(C=regularization, class_weight="balanced", max_iter=2000, random_state=20261109)
        model.fit(scaled[train], labels[train])
        score = macro_f1(labels[val], model.predict(scaled[val]), len(model.classes_))
        candidates.append((score, regularization, model))
    score, regularization, model = max(candidates, key=lambda candidate: candidate[0])
    # Absorb train-only standardization into the linear head; no pickle required.
    weights = model.coef_ / scaler.scale_[None]
    bias = model.intercept_ - weights @ scaler.mean_
    logits = matrix @ weights.T + bias
    temperature = fit_temperature(logits[val].astype(np.float32), labels[val])
    return weights.astype(np.float32), bias.astype(np.float32), float(temperature), {
        "criterion": "validation macro F1", "C": regularization, "val_macro_f1": score,
        "candidates": [{"C": c, "val_macro_f1": f1} for f1, c, _ in candidates],
        "standardization_fitted_on": "train", "class_weight": "balanced from training labels only"}


def main():
    """Use the isolated development workflow; never publish fixed-path weights."""
    from ml_training.skin_development import main as development_main
    return development_main()


if __name__ == "__main__":
    raise SystemExit(main())
