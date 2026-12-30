"""Image classification on a prepared sample manifest (publisher class-folder labels).

New training requires --development-only --output and a complete native RGB
review. It uses train/validation images only, offline model initialisation and
fresh unpromoted candidate bundles. Final evaluation is a separate protocol.
Scoring and image transformation helpers remain available for old checkpoints.
"""

from __future__ import annotations

# CLI-only process isolation; library imports keep the caller's device policy.
if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

from ml_training.common import (
    ROOT,
    Run,
    bootstrap_ci,
    read_samples,
    seed_worker,
    set_seed,
)
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / "backend"))
from app.services.evaluation_metrics import _auroc  # noqa: E402  (shared with the Validation Center)

MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
SPLITS = ("train", "val", "test")
ARCHITECTURES = {
    "resnet18": (models.resnet18, models.ResNet18_Weights.IMAGENET1K_V1),
    "efficientnet_b0": (models.efficientnet_b0, models.EfficientNet_B0_Weights.IMAGENET1K_V1),
    "efficientnet_b2": (models.efficientnet_b2, models.EfficientNet_B2_Weights.IMAGENET1K_V1),
    "convnext_tiny": (models.convnext_tiny, models.ConvNeXt_Tiny_Weights.IMAGENET1K_V1),
}
INTENSITY_NORMALIZATIONS = (None, "autocontrast")


class Autocontrast:
    """Per-image contrast stretch before tensor conversion, so scanner gain differences shrink (V9 domain mitigation)."""

    def __call__(self, image):
        return ImageOps.autocontrast(image)

    def __repr__(self) -> str:
        return "Autocontrast()"


class ImageSet(Dataset):
    def __init__(self, rows: list[dict], classes: list[str], transform):
        self.rows, self.index, self.transform = rows, {name: i for i, name in enumerate(classes)}, transform

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, item: int):
        row = self.rows[item]
        with Image.open(row["path"]) as image:
            tensor = self.transform(image.convert("RGB"))
        return tensor, self.index[row["label"]]


def build(arch: str, classes: int, *, pretrained: bool = True) -> nn.Module:
    constructor, weights = ARCHITECTURES[arch]
    model = constructor(weights=weights if pretrained else None)
    if arch.startswith("resnet"):
        model.fc = nn.Linear(model.fc.in_features, classes)
    else:
        model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, classes)
    return model


def transforms_for(size: int, intensity: str | None = None):
    if intensity not in INTENSITY_NORMALIZATIONS: raise ValueError("UNKNOWN_INTENSITY_NORMALIZATION:" + str(intensity))
    first = [Autocontrast()] if intensity == "autocontrast" else []
    train = transforms.Compose([*first,
        transforms.RandomResizedCrop(size, scale=(0.7, 1.0), ratio=(0.85, 1.18)),
        transforms.RandomHorizontalFlip(), transforms.RandomVerticalFlip(),
        transforms.ColorJitter(brightness=0.1, contrast=0.1, saturation=0.05),
        transforms.ToTensor(), transforms.Normalize(MEAN, STD),
    ])
    evaluate = transforms.Compose([*first, transforms.Resize(int(size * 1.14)), transforms.CenterCrop(size), transforms.ToTensor(), transforms.Normalize(MEAN, STD)])
    return train, evaluate


def summarize_class_distribution(rows: list[dict], classes: list[str]) -> dict:
    """Return deterministic, explicitly zero-filled class counts."""
    per_split = {
        split: {name: 0 for name in classes}
        for split in SPLITS
    }
    totals = {name: 0 for name in classes}
    for row in rows:
        label, split = row.get("label"), row.get("split")
        if label in totals:
            totals[label] += 1
            if split in per_split:
                per_split[split][label] += 1
    return {"per_split": per_split, "total": totals}


def classification_readiness(task: dict, preparation: dict, rows: list[dict], classes: list[str]) -> dict:
    """Reconcile registry readiness with the manifest actually being trained.

    Older generated registries may contain ``classes_below_minimum`` without the
    threshold or ``validation_ready`` fields. The declared rare-class list still
    fails closed for reportable validation while retaining an exploratory path.
    """
    distribution = summarize_class_distribution(rows, classes)
    minimum = preparation.get("minimum_samples_per_class", task.get("minimum_samples_per_class"))
    minimum = int(minimum) if minimum is not None else None
    declared = set(preparation.get("classes_below_minimum") or [])
    computed = {
        name for name, count in distribution["total"].items()
        if minimum is not None and count < minimum
    }
    rare_names = declared | computed
    ordered_names = [name for name in classes if name in rare_names]
    ordered_names += sorted(rare_names - set(classes))
    rare_classes = [
        {
            "class": name,
            "total": distribution["total"].get(name, 0),
            **{split: distribution["per_split"][split].get(name, 0) for split in SPLITS},
            "minimum_required": minimum,
        }
        for name in ordered_names
    ]
    source_flags = list(task.get("flags", []))
    effective_flags = list(source_flags)
    if rare_classes and "INSUFFICIENT_SAMPLES" not in effective_flags:
        effective_flags.append("INSUFFICIENT_SAMPLES")
    insufficient = "INSUFFICIENT_SAMPLES" in effective_flags
    registry_allows_validation = task.get("validation_ready") is not False
    validation_ready = bool(task.get("training_eligible")) and registry_allows_validation and not insufficient
    return {
        "validation_ready": validation_ready,
        "readiness": "READY_FOR_TRAINING" if validation_ready else "EXPLORATORY_TRAINING_ONLY",
        "run_scope": "STANDARD_INTERNAL_EVALUATION" if validation_ready else "EXPLORATORY_ONLY",
        "minimum_samples_per_class": minimum,
        "classes_below_minimum": rare_classes,
        "source_flags": source_flags,
        "effective_flags": effective_flags,
    }


def describe_rare_classes(readiness: dict) -> str:
    details = []
    for item in readiness["classes_below_minimum"]:
        details.append(
            f"{item['class']} (total={item['total']}, train={item['train']}, "
            f"val={item['val']}, test={item['test']})"
        )
    return "; ".join(details)


def require_exploratory_opt_in(readiness: dict, exploratory: bool) -> None:
    if readiness["validation_ready"] or exploratory:
        return
    rare = describe_rare_classes(readiness)
    reason = f" Rare classes: {rare}." if rare else ""
    raise SystemExit(
        "This dataset is not validation-ready and cannot be presented as a standard "
        f"evaluation run.{reason} Re-run with --exploratory to acknowledge the limitation."
    )


def class_imbalance_plan(train_rows: list[dict], classes: list[str], strategy: str) -> dict:
    """Build a deterministic loss-weighting plan from training data only.

    The balanced inverse-frequency formula is ``N / (K * n_c)``. This makes the
    aggregate contribution of each observed class equal without consulting the
    validation or test labels for optimisation.
    """
    if strategy not in {"none", "inverse_frequency"}:
        raise ValueError(f"Unsupported class-weighting strategy: {strategy}")
    if not classes:
        raise ValueError("Classification requires at least one output class.")
    counts = {name: 0 for name in classes}
    for row in train_rows:
        if row.get("label") in counts:
            counts[row["label"]] += 1
    missing = [name for name, count in counts.items() if count == 0]
    if missing:
        raise ValueError(
            "Every output class requires at least one training sample; "
            f"missing: {', '.join(missing)}"
        )

    weights = None
    formula = None
    if strategy == "inverse_frequency":
        sample_count, class_count = sum(counts.values()), len(classes)
        weights = {
            name: sample_count / (class_count * counts[name])
            for name in classes
        }
        formula = "w_c = N_train / (K * n_train,c)"
    return {
        "strategy": strategy,
        "enabled": strategy != "none",
        "formula": formula,
        "computed_from": "training split only",
        "training_counts": counts,
        "weights_by_class": weights,
        "normalization": "equal aggregate training-loss contribution per observed class" if weights else None,
    }


def class_weight_tensor(plan: dict, classes: list[str], dev: torch.device) -> torch.Tensor | None:
    weights = plan["weights_by_class"]
    if weights is None:
        return None
    return torch.tensor([weights[name] for name in classes], dtype=torch.float32, device=dev)


def classification_limitations(readiness: dict, imbalance: dict, group_unit: str = "near-duplicate group") -> list[str]:
    if group_unit == "subject cluster":
        separation = ("Subject ids come from the publisher's file names. Identical images occur under different subject ids, so subjects sharing an image "
                      "were joined into clusters, training subjects linked to the test set were removed, and the bootstrap resamples clusters; whether "
                      "an id denotes one patient cannot be verified.")
    elif group_unit == "patient":
        separation = ("Pseudonymous patient ids come from the publisher's folders. The publisher's validation split, used as the test set, shares no "
                      "patient with its training split; training patients were divided into train and validation, and the bootstrap resamples patients.")
    else:
        separation = ("The registry found no identifiers in sampled metadata, but the source provides no patient IDs; patient-level separation cannot "
                      "be verified. Splits keep confirmed near-duplicate groups together.")
    limitations = [
        separation,
        "Internal held-out test from the same source distribution; no external validation.",
        "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
        "Research-only output; not validated for clinical use.",
    ]
    if readiness["classes_below_minimum"]:
        threshold = readiness["minimum_samples_per_class"]
        threshold_text = f"the declared minimum of {threshold}" if threshold is not None else "the audit's declared minimum"
        limitations.insert(
            0,
            f"INSUFFICIENT_SAMPLES: classes below {threshold_text}: {describe_rare_classes(readiness)}. "
            "This run was explicitly exploratory; rare-class estimates are unstable and are not validation-ready.",
        )
    elif not readiness["validation_ready"]:
        limitations.insert(
            0,
            "The dataset registry marks this task as not validation-ready. This run was explicitly exploratory and its metrics are not eligible for validation claims.",
        )
    if imbalance["enabled"]:
        limitations.insert(
            1 if not readiness["validation_ready"] else 0,
            "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
        )
    return limitations


@torch.no_grad()
def logits_for(model: nn.Module, loader: DataLoader, dev: torch.device) -> tuple[np.ndarray, np.ndarray]:
    model.eval()
    outputs, targets = [], []
    for images, labels in loader:
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            outputs.append(model(images.to(dev, non_blocking=True)).float().cpu())
        targets.append(labels)
    return torch.cat(outputs).numpy(), torch.cat(targets).numpy()


def macro_f1(y: np.ndarray, pred: np.ndarray, classes: int) -> float:
    scores = []
    for k in range(classes):
        tp = np.sum((pred == k) & (y == k))
        fp = np.sum((pred == k) & (y != k))
        fn = np.sum((pred != k) & (y == k))
        scores.append(0.0 if 2 * tp + fp + fn == 0 else 2 * tp / (2 * tp + fp + fn))
    return float(np.mean(scores))


def balanced_accuracy(y: np.ndarray, pred: np.ndarray, classes: int) -> float:
    recalls = [np.mean(pred[y == k] == k) for k in range(classes) if np.any(y == k)]
    return float(np.mean(recalls))


def cohen_kappa(y: np.ndarray, pred: np.ndarray) -> float | None:
    observed = float(np.mean(y == pred))
    expected = float(sum(np.mean(y == k) * np.mean(pred == k) for k in np.union1d(y, pred)))
    return None if expected == 1 else (observed - expected) / (1 - expected)


def study_level_metrics(rows: list[dict], probabilities: np.ndarray, y: np.ndarray, classes: list[str]) -> dict:
    """The publisher labels studies, not images (MURA): a study's probability is the mean calibrated
    probability of the positive class over its views, thresholded at 0.5. Intervals resample patients."""
    positive = classes.index("abnormal") if "abnormal" in classes else 1
    members: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        members.setdefault(row["study_id"], []).append(index)
    studies = sorted(members)
    truth = np.array([int(y[members[s][0]] == positive) for s in studies])
    if any(len({int(y[i]) for i in members[s]}) > 1 for s in studies):
        raise ValueError("views of one study carry different labels")
    score = np.array([float(np.mean(probabilities[members[s], positive])) for s in studies])
    guess = (score >= 0.5).astype(int)
    patients = np.array([rows[members[s][0]]["group_id"] for s in studies])
    parts = np.array([rows[members[s][0]].get("body_part", "") for s in studies])

    def summary(idx: np.ndarray) -> dict:
        t, g = truth[idx], guess[idx]
        return {"studies": int(len(idx)), "abnormal": int(t.sum()), "auroc": _auroc(t, score[idx]), "accuracy": float(np.mean(t == g)),
                "sensitivity": float(np.mean(g[t == 1] == 1)) if np.any(t == 1) else None,
                "specificity": float(np.mean(g[t == 0] == 0)) if np.any(t == 0) else None, "cohen_kappa": cohen_kappa(t, g)}

    every = np.arange(len(studies))
    return {
        "aggregation": "mean calibrated P(abnormal) over the study's views; threshold 0.5", "unit": "study", "group_unit": "patient",
        **summary(every),
        "confidence_intervals_95": {
            "auroc": bootstrap_ci(lambda idx: _auroc(truth[idx], score[idx]), len(studies), patients, unit="patient"),
            "cohen_kappa": bootstrap_ci(lambda idx: cohen_kappa(truth[idx], guess[idx]), len(studies), patients, unit="patient"),
        },
        "per_body_part": {part: summary(np.flatnonzero(parts == part)) for part in sorted(set(parts)) if part},
    }


def softmax(logits: np.ndarray, temperature: float = 1.0) -> np.ndarray:
    scaled = logits / temperature
    scaled -= scaled.max(axis=1, keepdims=True)
    exp = np.exp(scaled)
    return exp / exp.sum(axis=1, keepdims=True)


def fit_temperature(logits: np.ndarray, targets: np.ndarray) -> float:
    """Temperature scaling (Guo et al., 2017) by NLL minimisation on validation logits."""
    log_t = torch.zeros(1, requires_grad=True)
    tensor, labels = torch.from_numpy(logits).float(), torch.from_numpy(targets).long()
    optimizer = torch.optim.LBFGS([log_t], lr=0.1, max_iter=200)

    def closure():
        optimizer.zero_grad()
        loss = nn.functional.cross_entropy(tensor / log_t.exp(), labels)
        loss.backward()
        return loss

    optimizer.step(closure)
    return float(log_t.exp().item())


def expected_calibration_error(probabilities: np.ndarray, targets: np.ndarray, bins: int = 15) -> float:
    confidence = probabilities.max(axis=1)
    correct = probabilities.argmax(axis=1) == targets
    edges = np.linspace(0, 1, bins + 1)
    ece = 0.0
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (confidence > low) & (confidence <= high)
        if mask.any():
            ece += mask.mean() * abs(correct[mask].mean() - confidence[mask].mean())
    return float(ece)


def train_candidate(
    arch: str,
    loaders: dict,
    classes: int,
    args,
    dev: torch.device,
    run: Run,
    loss_weights: torch.Tensor | None,
) -> tuple[dict, float, int]:
    model = build(arch, classes).to(dev)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, total_steps=args.epochs * len(loaders["train"]), pct_start=0.15)
    criterion = nn.CrossEntropyLoss(weight=loss_weights)
    best_state, best_f1, best_epoch = None, -1.0, -1
    for epoch in range(1, args.epochs + 1):
        model.train()
        running, seen = 0.0, 0
        for images, labels in loaders["train"]:
            images, labels = images.to(dev, non_blocking=True), labels.to(dev, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                loss = criterion(model(images), labels)
            loss.backward()
            optimizer.step()
            scheduler.step()
            running += loss.item() * len(labels)
            seen += len(labels)
        val_logits, val_targets = logits_for(model, loaders["val"], dev)
        f1 = macro_f1(val_targets, val_logits.argmax(1), classes)
        run.log(arch=arch, epoch=epoch, train_loss=round(running / seen, 4), val_macro_f1=round(f1, 4),
                gpu_peak_mib=int(torch.cuda.max_memory_allocated() / 2**20) if dev.type == "cuda" else None)
        if f1 > best_f1:
            best_state, best_f1, best_epoch = copy.deepcopy({k: v.cpu() for k, v in model.state_dict().items()}), f1, epoch
    return best_state, best_f1, best_epoch


def development_rows(rows: list[dict], *, enabled: bool, seed: int, max_train: int = 0, max_val: int = 0) -> list[dict]:
    """Remove test examples before deriving classes, fitting or opening images."""
    if not enabled:
        if max_train or max_val:
            raise ValueError("Sample caps require --development-only")
        return rows
    selected = []
    for split, maximum in (("train", max_train), ("val", max_val)):
        members = [row for row in rows if row["split"] == split]
        members.sort(key=lambda row: hashlib.sha256(f"{seed}:{row['entry']}".encode()).hexdigest())
        selected.extend(members[:maximum] if maximum else members)
    train_groups = {str(row["group_id"]) for row in selected if row["split"] == "train" and row.get("group_id") is not None}
    val_groups = {str(row["group_id"]) for row in selected if row["split"] == "val" and row.get("group_id") is not None}
    if train_groups & val_groups:
        raise ValueError("Development train/validation group leakage; curate the manifest before training")
    return selected


def main(argv: list[str] | None = None) -> int:
    """Compatibility CLI; all new runs use isolated development outputs."""
    from ml_training.classification_development import main as development_main
    return development_main(argv)


def write_model_card(*args, **kwargs):
    """The historical fixed-path publisher is retired."""
    raise PermissionError("FIXED_MODEL_CARD_PUBLICATION_RETIRED_USE_DEVELOPMENT_CANDIDATE")


if __name__ == "__main__":
    sys.exit(main())
