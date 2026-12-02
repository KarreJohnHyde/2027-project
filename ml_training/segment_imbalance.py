"""Class-imbalance options for 2-D segmentation development under a registered protocol.

ml_training/segment.py uses these only when --imbalance-protocol and --imbalance-arm are given. Without them its training,
selection, configuration and outputs are unchanged. Everything here is CPU-side and never trains. It reads the protocol,
the manifest's validation group ids and training or validation masks; test rows are refused.

Registered protocol: docs/validation/protocols/arcade-syntax-class-imbalance-v1.json (design approved, runs not approved).

* class_weight_vector: the protocol's per-class cross-entropy weights in the model's class order, background 1.0.
* CEWeightedDiceCELoss: MONAI DiceCELoss with the weights on the cross-entropy term only. MONAI 1.6's own `weight`
  argument also weights the Dice term, which the protocol excludes.
* image_sampling_weights and class_aware_sampler: each training image is drawn with probability proportional to the
  largest sampling factor among the classes in its mask, with replacement, from a seeded generator, one draw per
  training image per epoch.
* validation_partition and check_partition_support: the protocol's deterministic select/confirm split by near-duplicate
  group, refused unless it reproduces the registered counts.
* evaluate_half, selection_primary and acceptance: the protocol's selection and acceptance rules on stored predictions.
  Thresholds are read from the protocol file, never restated here.

    python -m ml_training.segment_imbalance check --protocol docs/validation/protocols/arcade-syntax-class-imbalance-v1.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
from typing import Sequence

import numpy as np
import torch
import torch.nn.functional as F
from monai.losses import DiceCELoss, DiceLoss
from PIL import Image
from torch import nn
from torch.utils.data import WeightedRandomSampler

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROTOCOL = ROOT / "docs/validation/protocols/arcade-syntax-class-imbalance-v1.json"
PROTOCOL_SCHEMA = "medtwin.training-protocol.v1"
RUNS_APPROVED_STATE = "RUNS_APPROVED"
ARM_OPTIONS = {
    "A0_baseline_retrain": {"weighted_ce": False, "class_aware_sampling": False},
    "A1_weighted_dice_ce": {"weighted_ce": True, "class_aware_sampling": False},
    "A2_class_aware_sampling": {"weighted_ce": False, "class_aware_sampling": True},
    "A3_weighted_and_sampled": {"weighted_ce": True, "class_aware_sampling": True},
}
ARM_SHORT = {name.split("_", 1)[0]: name for name in ARM_OPTIONS}
HALVES = ("select", "confirm")
WEIGHT_RANGE, FACTOR_RANGE = (1.0, 10.0), (1.0, 5.0)
_SEGMENT = re.compile(r'segment "([^"]+)"')


# ---- protocol --------------------------------------------------------------------------------------------------------
def _finite_in(values: dict, low: float, high: float) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and low <= v <= high for v in values.values())


def load_protocol(path: Path = DEFAULT_PROTOCOL) -> tuple[dict, str]:
    """The protocol and its SHA-256, after structural checks; nothing in it is changed or defaulted."""
    data = Path(path).read_bytes()
    protocol = json.loads(data)
    weights = (protocol.get("ce_class_weights") or {}).get("values") or {}
    factors = (protocol.get("image_sampling_factor") or {}).get("values") or {}
    partition = (protocol.get("data") or {}).get("validation_partition") or {}
    problems = []
    if protocol.get("schema_version") != PROTOCOL_SCHEMA or not re.fullmatch(r"[a-z0-9-]{3,96}", str(protocol.get("protocol_id", ""))):
        problems.append("schema or protocol_id")
    if set(protocol.get("arms") or {}) != set(ARM_OPTIONS):
        problems.append("arms")
    if not weights or set(weights) != set(factors):
        problems.append("weights and sampling factors must cover the same labels")
    if not _finite_in(weights, *WEIGHT_RANGE) or not _finite_in(factors, *FACTOR_RANGE):
        problems.append("weights in [1, 10] and factors in [1, 5]")
    if any(not isinstance((partition.get(half) or {}).get(key), int) for half in HALVES for key in ("images", "groups")):
        problems.append("validation_partition counts")
    if not (protocol.get("acceptance_criteria") or {}).get("primary") or not (protocol.get("acceptance_criteria") or {}).get("guards"):
        problems.append("acceptance_criteria")
    if problems:
        raise ValueError("PROTOCOL_INVALID: " + "; ".join(problems))
    return protocol, hashlib.sha256(data).hexdigest()


def require_runs_approved(protocol: dict) -> None:
    """Training under the protocol needs the owner's run approval recorded in the protocol itself; a design approval is not enough."""
    if protocol.get("state") != RUNS_APPROVED_STATE:
        raise PermissionError(f"PROTOCOL_RUNS_NOT_APPROVED: state is {protocol.get('state')!r}; use --prepare-only to check the setup")


def resolve_arm(arm: str) -> str:
    name = ARM_SHORT.get(arm, arm)
    if name not in ARM_OPTIONS:
        raise ValueError(f"ARM_UNKNOWN: {arm!r} (use one of {', '.join(ARM_SHORT)})")
    return name


def target_segments(protocol: dict) -> list[str]:
    """The rare segments the protocol targets, read from its per-half support counts (for example segment_16c_images)."""
    keys = protocol["data"]["validation_partition"]["confirm"]
    return sorted(key[len("segment_"):-len("_images")] for key in keys if key.startswith("segment_") and key.endswith("_images"))


def _check_names(protocol: dict, class_names: Sequence[str]) -> None:
    names = [str(name) for name in class_names]
    if len(set(names)) != len(names) or set(names) != set(protocol["ce_class_weights"]["values"]):
        raise ValueError("LABEL_SET_DOES_NOT_MATCH_PROTOCOL: the model's segment labels and the protocol's must be the same set")


def class_weight_vector(protocol: dict, class_names: Sequence[str]) -> list[float]:
    """Cross-entropy weight per output channel: index 0 is background (1.0), index k is class_names[k - 1]."""
    _check_names(protocol, class_names)
    values = protocol["ce_class_weights"]["values"]
    return [1.0] + [float(values[str(name)]) for name in class_names]


# ---- loss ------------------------------------------------------------------------------------------------------------
class CEWeightedDiceCELoss(nn.Module):
    """Unweighted soft Dice plus class-weighted cross-entropy, otherwise exactly MONAI's DiceCELoss(to_onehot_y=True, softmax=True)."""

    def __init__(self, ce_weight: Sequence[float]):
        super().__init__()
        weight = torch.as_tensor(list(ce_weight), dtype=torch.float32)
        if weight.ndim != 1 or not torch.isfinite(weight).all() or (weight <= 0).any():
            raise ValueError("CE_WEIGHTS_INVALID")
        self.dice = DiceLoss(to_onehot_y=True, softmax=True)
        self.register_buffer("ce_weight", weight)

    def forward(self, input: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        if input.shape[1] != self.ce_weight.numel():
            raise ValueError("CE_WEIGHTS_DO_NOT_MATCH_OUTPUT_CHANNELS")
        return self.dice(input, target) + F.cross_entropy(input, target.squeeze(1).long(), weight=self.ce_weight.to(input.device, input.dtype))


def build_criterion(ce_weight: Sequence[float] | None = None) -> nn.Module:
    """The baseline loss object when no weights are given, so the default path is the same code as before."""
    return DiceCELoss(to_onehot_y=True, softmax=True) if ce_weight is None else CEWeightedDiceCELoss(ce_weight)


# ---- masks and sampling ----------------------------------------------------------------------------------------------
def mask_labels(path: Path, n_classes: int) -> frozenset[int]:
    with Image.open(path) as image:
        values = np.unique(np.asarray(image))
    if values.size and (values.min() < 0 or values.max() > n_classes):
        raise ValueError(f"LABEL_INDEX_OUT_OF_RANGE: {Path(path).name} has values up to {int(values.max())}, {n_classes} classes")
    return frozenset(int(value) for value in values)


def _refuse_test(items: Sequence[dict]) -> None:
    if any(item.get("split") == "test" for item in items):
        raise PermissionError("TEST_ROWS_REFUSED")


def image_sampling_weights(train_items: Sequence[dict], class_names: Sequence[str], protocol: dict) -> tuple[np.ndarray, dict]:
    """Per-image draw weights (largest factor among the image's classes; 1.0 without foreground) and a coverage report."""
    _refuse_test(train_items)
    if any(item.get("split") != "train" for item in train_items):
        raise ValueError("TRAINING_ITEMS_ONLY")
    _check_names(protocol, class_names)
    factors = [1.0] + [float(protocol["image_sampling_factor"]["values"][str(name)]) for name in class_names]
    labels = [mask_labels(Path(item["mask_path"]), len(class_names)) for item in train_items]
    weights = np.array([max([factors[k] for k in found if k > 0], default=1.0) for found in labels], dtype=float)
    if not len(weights) or not np.isfinite(weights).all() or weights.min() < 1.0:
        raise ValueError("SAMPLING_WEIGHTS_INVALID")
    probability = weights / weights.sum()
    coverage = {}
    for index, name in enumerate(class_names, start=1):
        members = np.array([index in found for found in labels])
        coverage[str(name)] = {"train_images": int(members.sum()), "uniform_share_of_draws": round(float(members.mean()), 6),
                               "class_aware_share_of_draws": round(float(probability[members].sum()), 6)}
    return weights, {"draws_per_epoch": len(weights), "weight_min": float(weights.min()), "weight_max": float(weights.max()),
                     "coverage": coverage}


def exclude_flagged_train_rows(rows: Sequence[dict], protocol: dict) -> tuple[list[dict], int]:
    """Drop the training rows the manifest flags as cross-split near-duplicates, as the protocol declares (amendment
    2026-11-26). Validation and test rows are never dropped, so the trainer's full leakage check still runs on the rest."""
    rule = (protocol.get("data") or {}).get("train_exclusion")
    if not rule:
        return list(rows), 0
    kept = [row for row in rows if not (row.get("split") == "train" and str(row.get(rule["flag_column"], "")).strip() == "1")]
    excluded = len(rows) - len(kept)
    if excluded != rule["rows"]:
        raise ValueError(f"TRAIN_EXCLUSION_DOES_NOT_MATCH_PROTOCOL: {excluded} flagged training rows, the protocol declares {rule['rows']}")
    return kept, excluded


def class_aware_sampler(weights: np.ndarray, seed: int) -> WeightedRandomSampler:
    return WeightedRandomSampler(torch.as_tensor(weights, dtype=torch.double), num_samples=len(weights), replacement=True,
                                 generator=torch.Generator().manual_seed(seed))


# ---- validation partition --------------------------------------------------------------------------------------------
def half_of(protocol_id: str, group_id: str) -> str:
    return "select" if int(hashlib.sha256(f"{protocol_id}:{group_id}".encode("utf-8")).hexdigest(), 16) % 2 == 0 else "confirm"


def validation_partition(rows: Sequence[dict], protocol: dict) -> dict[str, str]:
    """image_id -> "select" or "confirm" for the validation rows, refused unless it reproduces the registered counts."""
    _refuse_test(rows)
    validation = [row for row in rows if row.get("split") == "val"]
    if not validation or any(not str(row.get("group_id", "")).strip() for row in validation):
        raise ValueError("VALIDATION_ROWS_WITH_GROUP_IDS_REQUIRED")
    partition = {str(row["image_id"]): half_of(protocol["protocol_id"], str(row["group_id"])) for row in validation}
    groups = {half: {str(row["group_id"]) for row in validation if partition[str(row["image_id"])] == half} for half in HALVES}
    declared = protocol["data"]["validation_partition"]
    observed = {half: {"images": sum(value == half for value in partition.values()), "groups": len(groups[half])} for half in HALVES}
    if groups["select"] & groups["confirm"] or any(observed[half][key] != declared[half][key] for half in HALVES for key in ("images", "groups")):
        raise ValueError(f"PARTITION_DOES_NOT_MATCH_PROTOCOL: observed {observed}")
    return partition


def check_partition_support(val_items: Sequence[dict], class_names: Sequence[str], partition: dict[str, str], protocol: dict) -> dict:
    """Images per half containing each target segment, refused unless equal to the registered counts."""
    _refuse_test(val_items)
    names = [str(name) for name in class_names]
    declared = protocol["data"]["validation_partition"]
    labels = [(partition[str(item["image_id"])], mask_labels(Path(item["mask_path"]), len(names))) for item in val_items]
    observed = {half: {} for half in HALVES}
    for label in target_segments(protocol):
        index = names.index(label) + 1
        for half in HALVES:
            observed[half][f"segment_{label}_images"] = sum(1 for where, found in labels if where == half and index in found)
    if any(observed[half][key] != declared[half][key] for half in HALVES for key in observed[half]):
        raise ValueError(f"PARTITION_SUPPORT_DOES_NOT_MATCH_PROTOCOL: observed {observed}")
    return observed


# ---- evaluation ------------------------------------------------------------------------------------------------------
def dice_by_class(prediction: np.ndarray, reference: np.ndarray, n_classes: int) -> dict[int, float]:
    """Per-class Dice with the trainer's convention: a class absent from both masks is not scored (segment.per_image_scores)."""
    result = {}
    for k in range(1, n_classes + 1):
        p, r = prediction == k, reference == k
        if p.any() or r.any():
            result[k] = float(2 * np.logical_and(p, r).sum() / (p.sum() + r.sum()))
    return result


def evaluate_half(predictions: dict[str, np.ndarray], references: dict[str, np.ndarray], class_names: Sequence[str],
                  targets: Sequence[str]) -> dict:
    """Protocol metrics on one validation half from stored masks (both at the model's resolution, keyed by image id)."""
    if set(predictions) != set(references) or not references:
        raise ValueError("PREDICTIONS_DO_NOT_MATCH_REFERENCES")
    names, n = [str(name) for name in class_names], len(class_names)
    scores = {}
    for image_id in sorted(references):
        prediction, reference = np.asarray(predictions[image_id]), np.asarray(references[image_id])
        if prediction.shape != reference.shape:
            raise ValueError(f"MASK_SHAPES_DIFFER: {image_id}")
        if max(int(prediction.max()), int(reference.max())) > n or min(int(prediction.min()), int(reference.min())) < 0:
            raise ValueError(f"LABEL_INDEX_OUT_OF_RANGE: {image_id}")
        scores[image_id] = (dice_by_class(prediction, reference, n), set(np.unique(prediction).tolist()), set(np.unique(reference).tolist()))
    per_segment = {}
    for index, name in enumerate(names, start=1):
        values = [dice[index] for dice, _, _ in scores.values() if index in dice]
        per_segment[name] = {"images_scored": len(values), "mean_dice": float(np.mean(values)) if values else None}
    target_metrics = {}
    for label in targets:
        index = names.index(str(label)) + 1
        with_reference = [image_id for image_id, (_, _, ref) in scores.items() if index in ref]
        without = [image_id for image_id, (_, _, ref) in scores.items() if index not in ref]
        false_positive = [image_id for image_id in without if index in scores[image_id][1]]
        target_metrics[str(label)] = {
            "images_with_reference": len(with_reference),
            "predicted_on_reference_images": sum(index in scores[image_id][1] for image_id in with_reference),
            "mean_dice": per_segment[str(label)]["mean_dice"],
            "false_positive_images": len(false_positive), "images_without_reference": len(without),
            "false_positive_share": len(false_positive) / len(without) if without else 0.0,
            "dice_on_reference_images": {image_id: scores[image_id][0][index] for image_id in with_reference}}
    image_means = [float(np.mean(list(dice.values()))) if dice else 1.0 for dice, _, _ in scores.values()]
    return {"n_images": len(scores), "image_ids": sorted(scores), "mean_foreground_dice_per_image": float(np.mean(image_means)),
            "per_segment": per_segment, "targets": target_metrics}


def selection_primary(metrics: dict) -> float:
    """The protocol's selection score: mean over the target segments of their mean per-image Dice (unscored counts as 0)."""
    return float(np.mean([target["mean_dice"] or 0.0 for target in metrics["targets"].values()]))


def selection_resolution(protocol: dict) -> float:
    resolution = protocol["schedule"].get("selection_primary_resolution")
    if not isinstance(resolution, (int, float)) or isinstance(resolution, bool) or not 0 < resolution < 1:
        raise ValueError("PROTOCOL_INVALID: schedule.selection_primary_resolution must be in (0, 1)")
    return float(resolution)


def selection_key(metrics: dict, resolution: float) -> tuple[float, float]:
    """The checkpoint key: the selection primary floored to the protocol's resolution, ties broken by the select half's
    mean foreground Dice per image.

    Flooring keeps noise-level primaries, such as 0.00008 from near-random early weights, from outranking every later
    epoch (amendment 2). The stopping rule counts epochs since this key last improved (amendment 1).
    """
    floored = math.floor(selection_primary(metrics) / resolution + 1e-9) * resolution
    return round(floored, 10), float(metrics["mean_foreground_dice_per_image"])


def stopping_patience(protocol: dict) -> int:
    patience = protocol["schedule"].get("early_stopping_patience_epochs")
    if not isinstance(patience, int) or isinstance(patience, bool) or patience < 1:
        raise ValueError("PROTOCOL_INVALID: schedule.early_stopping_patience_epochs must be a positive integer")
    return patience


def _bootstrap_setting(protocol: dict) -> tuple[int, int]:
    match = re.search(r"([\d,]+) resamples.*seed (\d+)", protocol["acceptance_criteria"]["bootstrap"])
    if not match:
        raise ValueError("PROTOCOL_BOOTSTRAP_UNREADABLE")
    return int(match.group(1).replace(",", "")), int(match.group(2))


def paired_lower_bound(candidate: dict[str, float], baseline: dict[str, float], groups: dict[str, str], *, resamples: int, seed: int) -> dict:
    """95 % group-bootstrap interval of the mean paired Dice difference (candidate - baseline) over the same images."""
    from ml_training.common import bootstrap_ci

    if set(candidate) != set(baseline) or not candidate:
        raise ValueError("PAIRED_IMAGES_DIFFER")
    ids = sorted(candidate)
    difference = np.array([candidate[i] - baseline[i] for i in ids])
    interval = bootstrap_ci(lambda index: float(difference[index].mean()), len(ids), np.array([groups[i] for i in ids]),
                            rounds=resamples, seed=seed, unit="validation near-duplicate group")
    return {"mean_difference": float(difference.mean()), "images": len(ids), **interval}


def top_segments_by_training_images(train_items: Sequence[dict], class_names: Sequence[str], count: int) -> list[str]:
    """The `count` segments present in the most training images; ties go to the lower class index."""
    _refuse_test(train_items)
    totals = np.zeros(len(class_names) + 1, dtype=int)
    for item in train_items:
        for label in mask_labels(Path(item["mask_path"]), len(class_names)):
            totals[label] += 1
    order = sorted(range(1, len(class_names) + 1), key=lambda index: (-totals[index], index))
    return [str(class_names[index - 1]) for index in order[:count]]


def acceptance(protocol: dict, candidate: dict, baseline: dict, groups: dict[str, str], top_segments: Sequence[str]) -> dict:
    """The protocol's acceptance and regression rules on the confirm half. Thresholds come from the protocol file."""
    if candidate["image_ids"] != baseline["image_ids"]:
        raise ValueError("CANDIDATE_AND_BASELINE_IMAGES_DIFFER")
    resamples, seed = _bootstrap_setting(protocol)
    rules = protocol["acceptance_criteria"]
    primary, guards = [], []
    for rule in rules["primary"]:
        label = _SEGMENT.search(rule["metric"]).group(1)
        target, reference = candidate["targets"][label], baseline["targets"][label]
        if "of" in rule:
            if rule["of"] != target["images_with_reference"]:
                raise ValueError(f"CONFIRM_SUPPORT_MISMATCH: {label} has {target['images_with_reference']} images, the protocol says {rule['of']}")
            value = target["predicted_on_reference_images"]
            primary.append({"rule": rule["metric"], "value": value, "minimum": rule["minimum"], "passed": value >= rule["minimum"]})
        else:
            bound = paired_lower_bound(target["dice_on_reference_images"], reference["dice_on_reference_images"], groups,
                                       resamples=resamples, seed=seed)
            floor = rule["and_group_bootstrap_95ci_lower_of_paired_difference_to_baseline_above"]
            mean_dice = target["mean_dice"] or 0.0
            passed = mean_dice >= rule["minimum"] and bound.get("status") == "COMPUTED" and bound["low"] > floor
            primary.append({"rule": rule["metric"], "value": mean_dice, "minimum": rule["minimum"], "paired_difference": bound, "passed": passed})
    for rule in rules["guards"]:
        metric = rule["metric"]
        if "predicted on confirm images not containing it" in metric:
            share = candidate["targets"][_SEGMENT.search(metric).group(1)]["false_positive_share"]
            guards.append({"rule": metric, "value": share, "maximum": rule["maximum_share"], "passed": share <= rule["maximum_share"]})
        elif metric.startswith("mean foreground Dice per image"):
            change = candidate["mean_foreground_dice_per_image"] - baseline["mean_foreground_dice_per_image"]
            guards.append({"rule": metric, "value": change, "minimum": rule["minimum_vs_baseline"], "passed": change >= rule["minimum_vs_baseline"]})
        elif "most frequent segments" in metric:
            count = int(re.search(r"each of the (\d+) most frequent", metric).group(1))
            if len(top_segments) != count:
                raise ValueError("TOP_SEGMENT_COUNT_DOES_NOT_MATCH_PROTOCOL")
            drops = {}
            for label in top_segments:
                before, after = baseline["per_segment"][label]["mean_dice"], candidate["per_segment"][label]["mean_dice"]
                drops[label] = None if before is None or after is None else before - after
            worst = max((drop for drop in drops.values() if drop is not None), default=0.0)
            guards.append({"rule": metric, "value": worst, "maximum": rule["maximum_drop_vs_baseline"], "per_segment_drop": drops,
                           "passed": worst <= rule["maximum_drop_vs_baseline"]})
        else:
            raise ValueError(f"GUARD_NOT_RECOGNISED: {metric}")
    passed = all(item["passed"] for item in primary + guards)
    return {"protocol_id": protocol["protocol_id"], "status": "PASSED_DECLARED_TARGET" if passed else "FAILED_DECLARED_TARGET",
            "primary": primary, "guards": guards, "target_98_percent": "NOT_COMPARABLE_TO_98_PERCENT",
            "scope": "PREDECLARED_RESEARCH_GATE_NOT_CLINICAL"}


# ---- command line ----------------------------------------------------------------------------------------------------
def _rows(manifest: Path) -> list[dict]:
    with manifest.open(encoding="utf-8") as handle:
        return [row for row in csv.DictReader(handle) if row["split"] in ("train", "val")]  # test rows are never read past this line


def recomputed_weights_and_factors(train_items: Sequence[dict], class_names: Sequence[str]) -> tuple[dict, dict]:
    """The protocol's rules recomputed from training masks: sqrt(median share / share) capped at 10, sqrt(median images / images) capped at 5."""
    n = len(class_names)
    pixels, images = np.zeros(n + 1, dtype=np.int64), np.zeros(n + 1, dtype=np.int64)
    for item in train_items:
        with Image.open(item["mask_path"]) as image:
            mask = np.asarray(image)
        counts = np.bincount(mask.ravel(), minlength=n + 1)
        if counts.size > n + 1:
            raise ValueError("LABEL_INDEX_OUT_OF_RANGE")
        pixels += counts
        images += counts > 0
    foreground = pixels[1:].sum()
    shares = {str(class_names[k - 1]): pixels[k] / foreground for k in range(1, n + 1)}
    counts = {str(class_names[k - 1]): int(images[k]) for k in range(1, n + 1)}
    median_share, median_images = statistics.median(shares.values()), statistics.median(counts.values())
    weights = {label: round(min(max((median_share / share) ** 0.5, 1.0), 10.0), 4) for label, share in shares.items()}
    factors = {label: round(min(max((median_images / max(count, 1)) ** 0.5, 1.0), 5.0), 4) for label, count in counts.items()}
    return weights, factors


def _read_masks(folder: Path, names: Sequence[str]) -> dict[str, np.ndarray]:
    result = {}
    for image_id in names:
        with Image.open(folder / f"{image_id}.png") as image:
            result[image_id] = np.asarray(image)
    return result


def evaluate_command(args, protocol: dict, sha: str, names: list[str], items: list[dict], partition: dict[str, str]) -> int:
    """Protocol metrics for stored prediction masks ({image_id}.png at the model's resolution) of one validation half."""
    ids = sorted(image_id for image_id, half in partition.items() if half == args.half)
    references = {}
    for item in items:
        if item["split"] == "val" and str(item["image_id"]) in ids:
            with Image.open(item["mask_path"]) as image:
                references[str(item["image_id"])] = np.asarray(image)
    targets = target_segments(protocol)
    candidate = evaluate_half(_read_masks(args.candidate, ids), references, names, targets)
    baseline = evaluate_half(_read_masks(args.baseline, ids), references, names, targets)
    result = {"protocol_id": protocol["protocol_id"], "protocol_sha256": sha, "half": args.half,
              "candidate": {"folder": str(args.candidate), "selection_primary": selection_primary(candidate)},
              "baseline": {"folder": str(args.baseline), "selection_primary": selection_primary(baseline)}}
    for role, metrics in (("candidate", candidate), ("baseline", baseline)):
        result[role]["targets"] = {label: {key: value for key, value in target.items() if key != "dice_on_reference_images"}
                                   for label, target in metrics["targets"].items()}
        result[role]["mean_foreground_dice_per_image"] = metrics["mean_foreground_dice_per_image"]
    if args.half == "confirm":
        if args.record is None or args.record.exists():
            raise PermissionError("CONFIRM_RECORD_REQUIRED_AND_WRITE_ONCE: the confirm half is evaluated once per frozen candidate")
        groups = {str(item["image_id"]): str(item["group_id"]) for item in items if item["split"] == "val"}
        top = top_segments_by_training_images([item for item in items if item["split"] == "train"], names, 10)
        result["acceptance"] = acceptance(protocol, candidate, baseline, groups, top)
        args.record.parent.mkdir(parents=True, exist_ok=True)
        with args.record.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
    print(json.dumps(result, indent=2))
    return 0


def load_segmenter(checkpoint: Path, expected_sha256: str):
    """A frozen 2-D segmenter checkpoint, refused unless its SHA-256 is the expected one."""
    data = Path(checkpoint).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError("CHECKPOINT_SHA256_MISMATCH: the frozen candidate is not the file given")
    import io

    payload = torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)
    params = dict(payload["arch_params"])
    if payload.get("arch") == "monai.networks.nets.UNet":
        from monai.networks.nets import UNet

        model = UNet(**{**params, "channels": tuple(params["channels"]), "strides": tuple(params["strides"])})
    else:
        from ml_training.pretrained_unet import ARCH_NAME, ResNetUNet

        if payload.get("arch") != ARCH_NAME:
            raise ValueError(f"ARCHITECTURE_UNSUPPORTED: {payload.get('arch')!r}")
        model = ResNetUNet(params["in_channels"], params["out_channels"], pretrained=False)
    model.load_state_dict(payload["state_dict"])
    return model.eval(), payload


def predict_half(protocol: dict, checkpoint: Path, expected_sha256: str, items: Sequence[dict], half: str,
                 partition: dict[str, str], class_names: Sequence[str], out: Path, *, batch_size: int = 4) -> dict:
    """Predict one validation half once with a frozen checkpoint: serving preprocessing, no test-time augmentation, CPU.

    The output folder must be new, so a half cannot be re-predicted into the same record. Masks are saved at the
    model's resolution as {image_id}.png, ready for the evaluate command.
    """
    from torch.utils.data import DataLoader

    from ml_training.segment import SegmentationSet, predict_masks  # imported here: segment.py imports this module

    _refuse_test(items)
    if half not in HALVES:
        raise ValueError("HALF_UNKNOWN")
    out = Path(out)
    if out.exists():
        raise PermissionError("PREDICTION_FOLDER_EXISTS: predictions for a half are written once")
    model, payload = load_segmenter(checkpoint, expected_sha256)
    if [str(name) for name in payload["classes"]] != [str(name) for name in class_names]:
        raise ValueError("CHECKPOINT_CLASS_ORDER_DIFFERS: the checkpoint and the evaluation use different class orders")
    chosen = sorted((item for item in items if item.get("split") == "val" and partition.get(str(item["image_id"])) == half),
                    key=lambda item: str(item["image_id"]))
    loader = DataLoader(SegmentationSet(chosen, int(payload["input_size"]), train=False, rgb=payload.get("color") == "rgb"),
                        batch_size=batch_size, num_workers=0)
    masks = predict_masks(model, loader, torch.device("cpu"), None)
    out.mkdir(parents=True)
    for item, mask in zip(chosen, masks):
        Image.fromarray(mask).save(out / f"{item['image_id']}.png")
    record = {"protocol_id": protocol["protocol_id"], "half": half, "images": len(chosen), "checkpoint_sha256": expected_sha256,
              "input_size": int(payload["input_size"]), "test_time_augmentation": None, "device": "cpu"}
    (out / "prediction-record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check", "evaluate", "predict"))
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--manifest", type=Path, default=ROOT / "_derived/datasets/arcade-syntax-segmentation/samples.csv")
    parser.add_argument("--masks", type=Path, default=ROOT / "_derived/datasets/arcade-syntax-segmentation/masks")
    parser.add_argument("--classes", type=Path, default=ROOT / "docs/validation/models/angiography_syntax_segmenter.json")
    parser.add_argument("--half", choices=HALVES, help="evaluate: the validation half the prediction folders cover")
    parser.add_argument("--candidate", type=Path, help="evaluate: folder of candidate prediction masks")
    parser.add_argument("--baseline", type=Path, help="evaluate: folder of baseline prediction masks")
    parser.add_argument("--record", type=Path, help="evaluate --half confirm: new file for the one acceptance record")
    parser.add_argument("--checkpoint", type=Path, help="predict: the frozen checkpoint")
    parser.add_argument("--sha256", help="predict: the checkpoint's expected SHA-256")
    parser.add_argument("--out", type=Path, help="predict: new folder for the masks")
    args = parser.parse_args(argv)
    if args.command == "evaluate" and not (args.half and args.candidate and args.baseline):
        parser.error("evaluate needs --half, --candidate and --baseline")
    if args.command == "predict" and not (args.half and args.checkpoint and args.sha256 and args.out):
        parser.error("predict needs --half, --checkpoint, --sha256 and --out")
    protocol, sha = load_protocol(args.protocol)
    names = [str(name) for name in json.loads(args.classes.read_text(encoding="utf-8"))["classes"]]
    rows = _rows(args.manifest)
    items = [{**row, "mask_path": str(args.masks / f"{row['split']}_{row['image_id']}.png")} for row in rows]
    train = [item for item in items if item["split"] == "train"]
    partition = validation_partition(rows, protocol)
    if args.command == "evaluate":
        return evaluate_command(args, protocol, sha, names, items, partition)
    if args.command == "predict":
        record = predict_half(protocol, args.checkpoint, args.sha256, items, args.half, partition, names, args.out)
        print(json.dumps(record, indent=2))
        return 0
    support = check_partition_support([item for item in items if item["split"] == "val"], names, partition, protocol)
    weights, factors = recomputed_weights_and_factors(train, names)
    mismatched = sorted(label for label in names if abs(weights[label] - protocol["ce_class_weights"]["values"][label]) > 1e-4
                        or abs(factors[label] - protocol["image_sampling_factor"]["values"][label]) > 1e-4)
    _, report = image_sampling_weights(train, names, protocol)
    result = {"protocol_id": protocol["protocol_id"], "protocol_sha256": sha, "state": protocol["state"],
              "partition": {half: sum(value == half for value in partition.values()) for half in HALVES}, "partition_support": support,
              "weights_and_factors_reproduced": not mismatched, "mismatched_labels": mismatched,
              "top_10_segments_by_training_images": top_segments_by_training_images(train, names, 10),
              "rare_segment_coverage": {label: report["coverage"][label] for label in target_segments(protocol)},
              "arms": {name: ARM_OPTIONS[name] for name in ARM_OPTIONS}, "runs_approved": protocol["state"] == RUNS_APPROVED_STATE}
    print(json.dumps(result, indent=2))
    return 0 if not mismatched else 1


if __name__ == "__main__":
    raise SystemExit(main())
