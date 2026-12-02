"""EchoNet reader/model compatibility helpers and isolated research CLI.

New runs require --development-only --output --source-audit, preserve all test
membership and source artifacts, and never automatically register a model.
Native EF errors and coverage are reported without a classification-accuracy claim.
"""

from __future__ import annotations

if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
import copy
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from ml_training.common import (MODEL_CARDS, REPORTS, ROOT, Run, bootstrap_ci, checkpoint_ref, device, load_resume, read_samples, register_model,
                                relative, save_resume, seed_worker, set_seed)

sys.path.insert(0, str(ROOT / "backend"))
from app.services import echo_inference as echo  # noqa: E402  (serving functions)

TASK_ID = "echonet-ef-regression"
MODEL_ID = "echonet_ef_r2plus1d"


def task_entry() -> tuple[dict, dict]:
    tasks = json.loads((ROOT / "dataset_registry" / "tasks.json").read_text(encoding="utf-8"))
    return next((d, t) for d in tasks["datasets"] for t in d["tasks"] if t["task_id"] == TASK_ID)


def channel_statistics(rows: list[dict], n: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    chosen = rng.choice(len(rows), size=min(n, len(rows)), replace=False)
    total, squares, count = np.zeros(3), np.zeros(3), 0
    for index in chosen:
        frames = echo.read_video(Path(rows[index]["path"])).frames.astype(np.float64)
        total += frames.sum(axis=(0, 1, 2))
        squares += (frames ** 2).sum(axis=(0, 1, 2))
        count += frames.shape[0] * frames.shape[1] * frames.shape[2]
    mean = total / count
    return mean.astype(np.float32), np.sqrt(squares / count - mean ** 2).astype(np.float32)


class ClipSet(Dataset):
    """Random clips with zero-padded short videos (training only) and a random shift of up to ``pad`` pixels."""

    def __init__(self, rows: list[dict], mean: np.ndarray, std: np.ndarray, train: bool, pad: int = 8):
        self.rows, self.mean, self.std, self.train, self.pad = rows, mean, std, train, pad

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int):
        row = self.rows[index]
        frames = echo.read_video(Path(row["path"])).frames
        need = echo.needed_frames()
        if len(frames) < need:
            frames = np.concatenate([frames, np.zeros((need - len(frames), *frames.shape[1:]), dtype=frames.dtype)])
        if self.train:
            start = int(np.random.randint(0, len(frames) - need + 1))
        else:
            starts = echo.clip_starts(len(frames), stride=1)
            start = starts[len(starts) // 2]
        x = echo.normalise(echo.clip(frames, start), self.mean, self.std)
        if self.train and self.pad:
            padded = np.pad(x, ((0, 0), (0, 0), (self.pad, self.pad), (self.pad, self.pad)))
            i, j = np.random.randint(0, 2 * self.pad + 1, size=2)
            x = padded[:, :, i:i + echo.SIZE, j:j + echo.SIZE]
        return torch.from_numpy(np.ascontiguousarray(x)), torch.tensor(float(row["ef"]), dtype=torch.float32)


def regression_metrics(truth: np.ndarray, predicted: np.ndarray) -> dict:
    error = predicted - truth
    total = float(((truth - truth.mean()) ** 2).sum())
    return {"mae": float(np.abs(error).mean()), "rmse": float(np.sqrt((error ** 2).mean())), "bias": float(error.mean()),
            "r2": float(1 - (error ** 2).sum() / total) if total else None, "n": int(len(truth))}


def auroc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    positives, negatives = scores[labels == 1], scores[labels == 0]
    if not len(positives) or not len(negatives):
        return None
    order = np.argsort(np.concatenate([positives, negatives]), kind="mergesort")
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    values = np.concatenate([positives, negatives])
    for value in np.unique(values):  # average ranks of ties
        tied = values == value
        ranks[tied] = ranks[tied].mean()
    return float((ranks[:len(positives)].sum() - len(positives) * (len(positives) + 1) / 2) / (len(positives) * len(negatives)))


def evaluate_split(network, rows: list[dict], mean: np.ndarray, std: np.ndarray, envelope: dict, dev) -> dict:
    """Serving path per video: read, input gate, multi-clip average."""
    accepted, refused, truth, predicted, names = 0, {}, [], [], []
    for row in rows:
        video = echo.read_video(Path(row["path"]))
        try:
            echo.check_video(video, envelope)
        except echo.EchoInputError as exc:
            code = str(exc).split(":")[0]
            refused[code] = refused.get(code, 0) + 1
            continue
        accepted += 1
        truth.append(float(row["ef"]))
        predicted.append(echo.predict(network, video, mean, std, dev)["ef_percent"])
        names.append(row["group_id"])
    truth_array, predicted_array = np.array(truth), np.array(predicted)
    groups = np.array(names)
    metrics = regression_metrics(truth_array, predicted_array)
    ci = {key: bootstrap_ci(lambda index, key=key: regression_metrics(truth_array[index], predicted_array[index])[key], len(truth), groups, unit="patient (one video)")
          for key in ("mae", "rmse", "r2")}
    reduced = (truth_array < 50).astype(int)
    discrimination = {"definition": "reference EF below 50%", "positives": int(reduced.sum()), "auroc_of_negative_estimate": auroc(reduced, -predicted_array),
                      "auroc_95ci": bootstrap_ci(lambda index: auroc(reduced[index], -predicted_array[index]), len(truth), groups, unit="patient (one video)")}
    return {"videos": len(rows), "accepted_by_gate": accepted, "refused_by_gate": refused, "metrics": metrics, "metrics_95ci": ci,
            "reduced_ef_discrimination": discrimination, "predictions": [{"video": n, "reference_ef": t, "estimated_ef": round(p, 3)}
                                                                         for n, t, p in zip(names, truth, predicted)]}


def main(argv=None) -> int:
    from ml_training.echo_development import main as development_main
    return development_main(argv)


if __name__ == "__main__":
    sys.exit(main())
