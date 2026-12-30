"""Isolated 2D segmentation development (MONAI U-Net) from recorded train/validation splits.

Protocol: masks are rasterised from the publisher's COCO polygons; the model is
trained on the train split and the epoch with the best validation mean
foreground Dice is kept. Test images are not opened or predicted. All new files
stay in a fresh development directory; registry promotion is a separate review.
Dice/IoU follow the validation kit's empty-mask convention.

    python -m ml_training.segment --task-id arcade-syntax-segmentation --model-id angiography_syntax_segmenter ...
"""

from __future__ import annotations

# CLI-only process isolation; library imports keep the caller's device policy.
if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
import copy
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import torch
from monai.losses import DiceCELoss
from monai.networks.nets import UNet
from PIL import Image
from pycocotools import mask as coco_mask
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision.transforms import InterpolationMode
from torchvision.transforms import functional as TF

from ml_training.common import ROOT, bootstrap_ci, load_resume, read_samples, save_resume, seed_worker, set_seed, sha256_file
from ml_training import segment_imbalance as imbalance
from ml_training.training_resume import RESUME_FILE, mark_test_started, restore_rng, rng_state, training_run_lock
from ml_training.authorization import require_training_authorization
from ml_training.cuda_memory import epoch_memory
from ml_training.development_run import DevelopmentRun
from ml_training.pretrained_unet import ARCH_NAME as RESNET_UNET_ARCH, ResNetUNet
from ml_training import v9_protocol, v9_segmentation

sys.path.insert(0, str(ROOT / "backend"))
from app.services.evaluation_metrics import _surface_distances  # noqa: E402  (same distances as the Validation Center)


BINARY_MASK_THRESHOLD = 127  # publisher masks saved as JPEG carry compression noise around the edge


def build_binary_masks(rows: list[dict], cache: Path, class_name: str) -> tuple[list[str], list[dict]]:
    """Single-class masks from publisher mask images (white = class), cached as class-index PNG."""
    cache.mkdir(parents=True, exist_ok=True)
    items = []
    for row in rows:
        target = cache / f"{row['split']}_{row['image_id']}.png"
        if not target.exists():
            with Image.open(row["mask_file"]) as mask_image, Image.open(row["path"]) as image:
                if mask_image.size != image.size:
                    raise ValueError(f"mask and image sizes differ for {row['image_id']}")
                mask = (np.asarray(mask_image.convert("L")) > BINARY_MASK_THRESHOLD).astype(np.uint8)
            Image.fromarray(mask).save(target)
        items.append({**row, "mask_path": str(target)})
    return [class_name], items


def build_masks(rows: list[dict], cache: Path, *, frozen_labels=None) -> tuple[list[str], list[dict]]:
    """Class-index masks (0 = background) cached as PNG; returns class names in id order."""
    cache.mkdir(parents=True, exist_ok=True)
    categories: dict[int, str] = {}
    by_file: dict[str, dict] = {}
    selected_ids: dict[str, set[int]] = {}
    if frozen_labels is not None:
        for row in rows:
            selected_ids.setdefault(row["annotation_file"], set()).add(int(row["image_id"]))
    for row in rows:
        if row["annotation_file"] not in by_file:
            data = json.loads(Path(row["annotation_file"]).read_text(encoding="utf-8"))
            categories.update({item["id"]: item["name"] for item in data["categories"]})
            grouped: dict[int, list] = {}
            for annotation in data["annotations"]:
                if frozen_labels is not None and annotation["image_id"] not in selected_ids[row["annotation_file"]]:
                    continue
                grouped.setdefault(annotation["image_id"], []).append(annotation)
            by_file[row["annotation_file"]] = grouped
    used = sorted({a["category_id"] for grouped in by_file.values() for anns in grouped.values() for a in anns})
    if frozen_labels is not None:
        selected = sorted(k for k, name in categories.items() if str(name) in frozen_labels)
        if len(selected) != len(frozen_labels) or not set(used).issubset(selected):
            raise ValueError("COCO_CATEGORIES_DO_NOT_MATCH_FROZEN_LABELS")
        used = selected
    index = {category: position + 1 for position, category in enumerate(used)}
    items = []
    for row in rows:
        target = cache / f"{row['split']}_{row['image_id']}.png"
        with Image.open(row["path"]) as image:
            width, height = image.size
        if not target.exists():
            mask = np.zeros((height, width), dtype=np.uint8)
            for annotation in sorted(by_file[row["annotation_file"]].get(int(row["image_id"]), []), key=lambda a: a["area"], reverse=True):
                polygons = [p for p in annotation["segmentation"] if len(p) >= 6] if isinstance(annotation["segmentation"], list) else []
                if not polygons:
                    continue
                rle = coco_mask.merge(coco_mask.frPyObjects(polygons, height, width))
                mask[coco_mask.decode(rle) > 0] = index[annotation["category_id"]]
            Image.fromarray(mask).save(target)
        items.append({**row, "mask_path": str(target)})
    return [categories[category] for category in used], items


def standardise(tensor: torch.Tensor) -> torch.Tensor:
    """Per-image, per-channel standardisation (the inference adapter applies the same)."""
    mean = tensor.mean(dim=(1, 2), keepdim=True)
    std = tensor.std(dim=(1, 2), keepdim=True)
    return (tensor - mean) / (std + 1e-6)


class SegmentationSet(Dataset):
    def __init__(self, items: list[dict], size: int, train: bool, rgb: bool = False):
        self.items, self.size, self.train, self.mode = items, size, train, "RGB" if rgb else "L"

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, position: int):
        item = self.items[position]
        with Image.open(item["path"]) as image:
            # Materialise the resized images before their source file handles are
            # closed. PIL transformations can otherwise retain a lazy reference
            # to ``image.fp`` and fail later in DataLoader workers during affine
            # augmentation.
            picture = TF.resize(image.convert(self.mode), [self.size, self.size], interpolation=InterpolationMode.BILINEAR).copy()
        with Image.open(item["mask_path"]) as image:
            mask = TF.resize(image, [self.size, self.size], interpolation=InterpolationMode.NEAREST).copy()
        if self.train:
            angle = float(np.random.uniform(-10, 10))
            scale = float(np.random.uniform(0.9, 1.1))
            picture = TF.affine(picture, angle=angle, translate=[0, 0], scale=scale, shear=[0.0], interpolation=InterpolationMode.BILINEAR)
            mask = TF.affine(mask, angle=angle, translate=[0, 0], scale=scale, shear=[0.0], interpolation=InterpolationMode.NEAREST)
            picture = TF.adjust_contrast(TF.adjust_brightness(picture, float(np.random.uniform(0.9, 1.1))), float(np.random.uniform(0.9, 1.1)))
        tensor = TF.to_tensor(picture)
        # Grayscale keeps the original whole-image standardisation (one channel: identical).
        tensor = standardise(tensor) if self.mode == "RGB" else (tensor - tensor.mean()) / (tensor.std() + 1e-6)
        return tensor, torch.from_numpy(np.asarray(mask, dtype=np.int64))[None]


def per_image_scores(prediction: np.ndarray, reference: np.ndarray, classes: int) -> dict:
    """Dice per class with the kit's convention (both empty -> not counted for that class)."""
    dice = {}
    for k in range(1, classes + 1):
        p, r = prediction == k, reference == k
        if not p.any() and not r.any():
            continue
        dice[k] = 2 * np.logical_and(p, r).sum() / (p.sum() + r.sum())
    vessel_p, vessel_r = prediction > 0, reference > 0
    total = vessel_p.sum() + vessel_r.sum()
    vessel_dice = 2 * np.logical_and(vessel_p, vessel_r).sum() / total if total else 1.0
    union = np.logical_or(vessel_p, vessel_r).sum()
    vessel_iou = np.logical_and(vessel_p, vessel_r).sum() / union if union else 1.0
    return {"dice": dice, "vessel_dice": float(vessel_dice), "vessel_iou": float(vessel_iou)}


TEST_TIME_AUGMENTATIONS = (None, "hflip")


def tta_logits(model, images: torch.Tensor, tta: str | None) -> torch.Tensor:
    """Logits, optionally averaged with the horizontally flipped prediction (the serving adapter does the same)."""
    logits = model(images).float()
    if tta == "hflip":
        logits = (logits + torch.flip(model(torch.flip(images, dims=[3])).float(), dims=[3])) / 2
    elif tta is not None:
        raise ValueError("UNSUPPORTED_TEST_TIME_AUGMENTATION")
    return logits


@torch.no_grad()
def predict_masks(model, loader, dev, tta: str | None = None) -> list[np.ndarray]:
    model.eval()
    outputs = []
    for images, _masks in loader:
        with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
            logits = tta_logits(model, images.to(dev), tta)
        outputs.extend(logits.float().argmax(1).cpu().numpy().astype(np.uint8))
    return outputs


def single_thread_batches(loader) -> list[tuple[torch.Tensor, torch.Tensor]]:
    """Every batch of an in-process loader, built with one intra-op thread as a DataLoader worker builds it."""
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        return [(images, masks) for images, masks in loader]
    finally:
        torch.set_num_threads(threads)


def references(items: list[dict], size: int) -> list[np.ndarray]:
    result = []
    for item in items:
        with Image.open(item["mask_path"]) as image:
            result.append(np.asarray(TF.resize(image, [size, size], interpolation=InterpolationMode.NEAREST), dtype=np.uint8))
    return result


def summarise(predictions, refs, classes: int, names: list[str], groups: np.ndarray | None) -> dict:
    scores = [per_image_scores(p, r, classes) for p, r in zip(predictions, refs)]
    per_class = []
    for k in range(1, classes + 1):
        values = [s["dice"][k] for s in scores if k in s["dice"]]
        per_class.append({"segment": names[k - 1], "images": len(values), "mean_dice": float(np.mean(values)) if values else None})
    image_means = np.array([np.mean(list(s["dice"].values())) if s["dice"] else 1.0 for s in scores])
    vessel = np.array([s["vessel_dice"] for s in scores])
    distances = [_surface_distances(r > 0, p > 0, (1.0, 1.0)) for p, r in zip(predictions, refs)]
    hd95 = [d["hausdorff_95"] for d in distances if d]
    defined = [item["mean_dice"] for item in per_class if item["mean_dice"] is not None]
    result = {
        "n_images": len(scores), "mean_foreground_dice_per_image": float(image_means.mean()), "macro_segment_dice": float(np.mean(defined)) if defined else None,
        "vessel_dice": float(vessel.mean()), "vessel_iou": float(np.mean([s["vessel_iou"] for s in scores])),
        "vessel_hd95_px_at_model_resolution": float(np.mean(hd95)) if hd95 else None, "per_segment": per_class,
    }
    if groups is not None:
        result["confidence_intervals_95"] = {
            "mean_foreground_dice_per_image": bootstrap_ci(lambda idx: float(image_means[idx].mean()), len(scores), groups),
            "vessel_dice": bootstrap_ci(lambda idx: float(vessel[idx].mean()), len(scores), groups),
        }
    return result


def development_rows(rows: list[dict]) -> list[dict]:
    """Check all recorded splits before excluding test rows from development."""
    groups, paths, content, keys = {}, {}, {}, set()
    for row in rows:
        split, group = row.get("split"), row.get("group_id")
        if split not in {"train", "val", "test"} or group is None or not str(group).strip():
            raise ValueError("COMPLETE_SPLIT_AND_GROUP_IDENTITIES_REQUIRED")
        if groups.setdefault(str(group), split) != split:
            raise ValueError("CROSS_SPLIT_GROUP_LEAKAGE")
        path = str(Path(row["path"]).resolve()).casefold()
        if paths.setdefault(path, split) != split:
            raise ValueError("CROSS_SPLIT_IMAGE_PATH_LEAKAGE")
        recorded = row.get("image_sha256")
        if recorded and content.setdefault(recorded, split) != split:
            raise ValueError("CROSS_SPLIT_RECORDED_CONTENT_LEAKAGE")
        image_id = str(row.get("image_id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", image_id) or (split, image_id) in keys:
            raise ValueError("UNIQUE_SAFE_SPLIT_IMAGE_IDS_REQUIRED")
        keys.add((split, image_id))
    return [row for row in rows if row["split"] in {"train", "val"}]


def bound_protocol(path: Path, model_id: str, task_id: str) -> tuple[dict, str]:
    """A final test runs only under a protocol declared beforehand for exactly this model and task."""
    record = json.loads(path.read_text(encoding="utf-8"))
    if (record.get("status") != "DECLARED_BEFORE_RUN" or record.get("model_id") != model_id or record.get("task_id") != task_id
            or not record.get("primary_metric")):
        raise ValueError("PROTOCOL_DECLARED_FOR_THIS_MODEL_AND_TASK_REQUIRED")
    return record, sha256_file(path)


def development_summary(predictions, refs, classes, names, groups, rounds):
    result = summarise(predictions, refs, classes, names, None)
    result["reference_empty_images"] = sum(not reference.any() for reference in refs)
    result["prediction_empty_images"] = sum(not prediction.any() for prediction in predictions)
    result["surface_distance_defined_images"] = int(sum(reference.any() and prediction.any() for reference, prediction in zip(refs, predictions)))
    if len(set(groups)) < 20:
        intervals = {"status": "NOT_COMPUTED_TOO_FEW_RECORDED_GROUPS", "minimum_groups": 20}
    else:
        values = np.array([np.mean(list(per_image_scores(p, r, classes)["dice"].values()))
                           if per_image_scores(p, r, classes)["dice"] else 1.0 for p, r in zip(predictions, refs)])
        interval = bootstrap_ci(lambda index: float(values[index].mean()), len(values), groups, rounds=rounds,
                                unit="recorded source group")
        if interval.get("status") == "COMPUTED" and interval["low"] == interval["high"]:
            interval = {"status": "NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL"}
        intervals = {"mean_foreground_dice_per_image": interval}
    result["confidence_intervals_95"] = intervals
    result["interval_scope"] = "CONDITIONAL_REUSED_DEVELOPMENT_VALIDATION_NOT_INDEPENDENT_FINAL_EVIDENCE"
    result["foreground_dice"] = result["vessel_dice"]
    result["foreground_iou"] = result["vessel_iou"]
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--development-only", required=True, action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--display-name", required=True)
    parser.add_argument("--modality", required=True)
    parser.add_argument("--anatomy", required=True)
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--seed", type=int, default=20261024)
    parser.add_argument("--rgb", action="store_true")
    parser.add_argument("--foreground-label")
    parser.add_argument("--bootstrap", type=int, default=200)
    parser.add_argument("--exploratory", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--arch", choices=("monai_unet", "resnet18_unet", "resnet34_unet", "convnext_tiny_unetpp"), default="monai_unet",
                        help="resnet18_unet / resnet34_unet: U-Net decoder over that ImageNet ResNet; convnext_tiny_unetpp: U-Net++ "
                             "over ImageNet ConvNeXt-Tiny; encoder weights from the local torch cache only")
    parser.add_argument("--boundary-loss-weight", type=float, default=0.0,
                        help="Add this weight times the boundary loss (ml_training.v9_segmentation) to Dice-CE")
    parser.add_argument("--oversample-column", help="Manifest column for training-row oversampling, e.g. head_circumference_mm")
    parser.add_argument("--oversample-below", type=float, help="Rows whose --oversample-column is below this value are drawn more often")
    parser.add_argument("--oversample-factor", type=float, default=1.0, help="Sampling weight for those rows (others weigh 1)")
    parser.add_argument("--training-protocol", type=Path, help="Registered V9 training protocol; training needs its recorded run approval")
    parser.add_argument("--protocol", type=Path, help="Protocol JSON declared before training; required by --final-test")
    parser.add_argument("--final-test", action="store_true",
                        help="After validation-only selection, predict and score the protected test split exactly once")
    parser.add_argument("--tta", choices=("none", "hflip"), default="none",
                        help="Prediction-time augmentation used for validation, test and serving (recorded in the checkpoint)")
    parser.add_argument("--resume", action="store_true",
                        help="Continue an interrupted run in --output from its resume.pt (identical settings, test split never opened)")
    parser.add_argument("--imbalance-protocol", type=Path, default=None,
                        help="Opt-in registered class-imbalance protocol JSON (requires --imbalance-arm)")
    parser.add_argument("--imbalance-arm", default=None,
                        help="Opt-in protocol arm (A0..A3 or full arm name; requires --imbalance-protocol)")
    return parser


# Opt-in settings left at their defaults stay out of the recorded configuration, so earlier runs keep their identity.
OPT_IN_DEFAULTS = {"imbalance_protocol": None, "imbalance_arm": None, "boundary_loss_weight": 0.0, "oversample_column": None,
                   "oversample_below": None, "oversample_factor": 1.0, "training_protocol": None}


def run_config(args) -> dict:
    return {
        key: value
        for key, value in vars(args).items()
        if key != "resume" and not (key in OPT_IN_DEFAULTS and value == OPT_IN_DEFAULTS[key])
    }


def run_identity(config: dict, *, protocol_sha: str | None, manifest_sha: str, imbalance_sha: str | None = None) -> dict:
    identity = {
        "config": json.loads(json.dumps(config, default=str)),
        "protocol_sha256": protocol_sha,
        "split_manifest_sha256": manifest_sha,
        "trainer_sha256": sha256_file(Path(__file__)),
    }
    if imbalance_sha is not None:
        identity["imbalance_protocol_sha256"] = imbalance_sha
    return identity


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if (not 32 <= args.size <= 1024 or args.size % 16 or not 1 <= args.epochs <= 200
            or not 1 <= args.batch_size <= 16 or not 0 <= args.workers <= 4 or not 1 <= args.threads <= 4
            or not 100 <= args.bootstrap <= 1000 or not math.isfinite(args.lr) or not 0 < args.lr <= 0.01):
        parser.error("Use bounded size divisible by 16, epochs, batch, workers, threads, bootstrap and learning rate")
    if args.arch != "monai_unet" and args.size % 32:
        parser.error(f"{args.arch} needs an input size divisible by 32")
    if (args.oversample_column is None) != (args.oversample_below is None) or args.oversample_factor < 1 or args.oversample_factor > 20:
        parser.error("--oversample-column and --oversample-below go together, with a factor from 1 to 20")
    if not 0 <= args.boundary_loss_weight <= 10:
        parser.error("--boundary-loss-weight must be from 0 to 10")
    if (args.imbalance_protocol is not None) and (args.oversample_column or args.boundary_loss_weight):
        parser.error("The class-imbalance protocol arms define their own loss and sampling")
    if args.final_test and args.protocol is None:
        parser.error("--final-test requires --protocol")
    if (args.imbalance_protocol is None) != (args.imbalance_arm is None):
        parser.error("--imbalance-protocol and --imbalance-arm must be provided together")
    if args.imbalance_protocol is not None:
        if args.final_test or args.protocol is not None:
            parser.error("--imbalance-protocol cannot be combined with --final-test or --protocol")
        try:
            imbalance.resolve_arm(args.imbalance_arm)
        except ValueError as exc:
            parser.error(str(exc))
    require_training_authorization(args.model_id, args.task_id)
    if args.imbalance_protocol is not None and not args.prepare_only:
        imb_protocol, _imb_sha = imbalance.load_protocol(args.imbalance_protocol)
        imbalance.require_runs_approved(imb_protocol)
    with training_run_lock(DevelopmentRun.output_location(args.output)):
        return run_development(args)


def run_development(args) -> int:
    tta = None if args.tta == "none" else args.tta
    protocol, protocol_sha = bound_protocol(args.protocol, args.model_id, args.task_id) if args.protocol else (None, None)
    training_protocol = v9_protocol.bind(args.training_protocol, model_id=args.model_id, task_id=args.task_id,
        candidates=[args.arch + "_pretrained"], training=not args.prepare_only, input_size=args.size) if args.training_protocol else None
    imb_protocol, imb_sha, imb_arm = (None, None, None)
    if args.imbalance_protocol is not None:
        imb_protocol, imb_sha = imbalance.load_protocol(args.imbalance_protocol)
        imb_arm = imbalance.resolve_arm(args.imbalance_arm)
        if not args.prepare_only:
            imbalance.require_runs_approved(imb_protocol)
    tasks_path = ROOT / "dataset_registry/tasks.json"
    registry_path = ROOT / "model_registry/models.json"
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    dataset, task = next((d, t) for d in tasks["datasets"] for t in d["tasks"] if t["task_id"] == args.task_id)
    require_training_authorization(args.model_id, dataset["id"])
    if task.get("type") not in {"SEGMENTATION", "SEGMENTATION_MASK_FOLDERS"}:
        raise ValueError("SUPPORTED_2D_SEGMENTATION_TASK_REQUIRED")
    if not task["training_eligible"]:
        raise PermissionError("DATASET_NOT_TRAINING_ELIGIBLE")
    if task.get("validation_ready") is not True and not args.exploratory:
        raise PermissionError("EXPLORATORY_OPT_IN_REQUIRED")
    from ml_training.volumetric_manifest import enforce_training_license
    rights = enforce_training_license({"dataset_id": dataset["id"]}, tasks_path)
    prep = task["preparation"]
    manifest_path = Path(prep["sample_manifest"])
    all_rows = read_samples(manifest_path)
    train_rows_excluded = 0
    if imb_protocol is not None:  # protocol-declared exclusion; the leakage check below still covers every remaining row
        checked_rows, train_rows_excluded = imbalance.exclude_flagged_train_rows(all_rows, imb_protocol)
    else:
        checked_rows = all_rows
    rows = development_rows(checked_rows)
    val_partition: dict[str, str] | None = None
    val_partition_counts: dict[str, int] | None = None
    if imb_protocol is not None:
        val_partition = imbalance.validation_partition(rows, imb_protocol)
        val_partition_counts = {half: sum(value == half for value in val_partition.values()) for half in imbalance.HALVES}
        rows = [row for row in rows if row["split"] == "train" or val_partition[str(row["image_id"])] == "select"]
    partitions = {split: [row for row in rows if row["split"] == split] for split in ("train", "val")}
    if len(partitions["train"]) < args.batch_size or not partitions["val"]:
        raise ValueError("COMPLETE_TRAINING_BATCH_AND_VALIDATION_REQUIRED")
    originals = {str(path): sha256_file(path) for path in (tasks_path, registry_path, manifest_path)}
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    existing = next((row for row in registry.get("models", []) if row.get("model_id") == args.model_id), None)
    if existing:
        for key in ("checkpoint_path", "evaluation_report_path", "model_card_path"):
            name = existing.get("artifact_bundle", {}).get(key)
            if name and (ROOT / name).is_file(): originals[str(ROOT / name)] = sha256_file(ROOT / name)
    config = run_config(args)
    # Everything that defines this run; a resume must present the identical identity (ml_training/training_resume.py).
    identity = run_identity(config, protocol_sha=protocol_sha, manifest_sha=sha256_file(manifest_path), imbalance_sha=imb_sha)
    resuming = args.resume and args.output.exists()
    if resuming:
        run = DevelopmentRun.reopen(args.model_id, args.task_id, config, args.output)
        if sha256_file(run.child("split-manifest.csv")) != identity["split_manifest_sha256"]:
            raise ValueError("RESUME_SPLIT_MANIFEST_CHANGED")
    else:
        run = DevelopmentRun(args.model_id, args.task_id, config, args.output)
        snapshot = {
            "originals": originals, "rights": rights,
            "source_code_sha256": sha256_file(Path(__file__)), "manifest_roles": {split: len(value) for split, value in partitions.items()},
            "protected_test_rows": sum(row["split"] == "test" for row in all_rows),
            "protocol": {"path": str(args.protocol), "sha256": protocol_sha, "final_test": args.final_test} if protocol else None,
            "training_protocol": training_protocol,
            "scope": "RECORDED_GROUP_PATH_AND_CONTENT_FIELDS_NOT_NEW_CLINICAL_OR_FULL_BYTE_AUDIT",
        }
        if imb_protocol is not None:
            snapshot["imbalance"] = {
                "protocol_id": imb_protocol["protocol_id"],
                "protocol_sha256": imb_sha,
                "arm": imb_arm,
                "partition": val_partition_counts,
                "train_rows_excluded_as_cross_split_duplicates": train_rows_excluded,
                "confirm_half": "NOT_OPENED",
            }
        run.write_json("source-snapshot.json", snapshot)
        run.copy_file("split-manifest.csv", manifest_path)
    if args.prepare_only:
        run.write_json("preparation.json", {"status": "PREPARED_NOT_TRAINED", "model_constructed": False,
            "source_images_opened": 0, "test_images_fitted_or_predicted": 0, "registry_promoted": False})
        return 0
    cache = run.child("mask-cache")
    binary = "mask_file" in rows[0]
    if binary:
        names, items = build_binary_masks(rows, cache, task.get("class_name", args.foreground_label or "foreground"))
    else:
        frozen_labels = set(imb_protocol["ce_class_weights"]["values"]) if imb_protocol is not None else None
        names, items = build_masks(rows, cache, frozen_labels=frozen_labels)
    classes = len(names)
    if not classes or len(set(names)) != classes: raise ValueError("NONEMPTY_UNIQUE_FOREGROUND_CLASSES_REQUIRED")
    foreground = names[0] if classes == 1 else args.foreground_label or "foreground"
    splits = {split: [item for item in items if item["split"] == split] for split in ("train", "val")}
    torch.set_num_threads(args.threads)
    set_seed(args.seed)
    if args.device == "cuda" and (not torch.cuda.is_available() or torch.cuda.device_count() == 0):
        raise RuntimeError("EXPLICIT_CUDA_DEVICE_UNAVAILABLE")
    dev = torch.device(args.device)
    channels = 3 if args.rgb else 1
    if args.arch in ("resnet18_unet", "resnet34_unet"):
        encoder = args.arch.split("_")[0]
        network = ResNetUNet(channels, classes + 1, pretrained=True, encoder=encoder)
        architecture = {"spatial_dims": 2, "in_channels": channels, "out_channels": classes + 1, "encoder": encoder,
                        "encoder_source": network.encoder_source}
        model = network.to(dev)
    elif args.arch == "convnext_tiny_unetpp":
        network = v9_segmentation.ConvNeXtUNetPP(channels, classes + 1, pretrained=True)
        architecture = {"spatial_dims": 2, "in_channels": channels, "out_channels": classes + 1, "encoder": "convnext_tiny",
                        "decoder": "unet++", "encoder_source": network.encoder_source}
        model = network.to(dev)
    else:
        architecture = {"spatial_dims": 2, "in_channels": channels, "out_channels": classes + 1,
                        "channels": [32, 64, 128, 256, 512], "strides": [2, 2, 2, 2], "num_res_units": 2, "norm": "batch"}
        model = UNet(**{**architecture, "channels": tuple(architecture["channels"]), "strides": tuple(architecture["strides"])}).to(dev)
    imb_arm_opts = imbalance.ARM_OPTIONS[imb_arm] if imb_arm is not None else None
    ce_weights = None
    sampling_report = None
    if imb_protocol is not None and imb_arm_opts is not None:
        ce_weights = imbalance.class_weight_vector(imb_protocol, names) if imb_arm_opts["weighted_ce"] else None
        criterion = imbalance.build_criterion(ce_weights)
        if imb_arm_opts["class_aware_sampling"]:
            sample_weights, sampling_report = imbalance.image_sampling_weights(splits["train"], names, imb_protocol)
            sampler = imbalance.class_aware_sampler(sample_weights, args.seed)
            loader = DataLoader(SegmentationSet(splits["train"], args.size, train=True, rgb=args.rgb), batch_size=args.batch_size,
                sampler=sampler, shuffle=False, num_workers=args.workers, worker_init_fn=seed_worker,
                generator=torch.Generator().manual_seed(args.seed), persistent_workers=args.workers > 0, drop_last=False)
        else:
            loader = DataLoader(SegmentationSet(splits["train"], args.size, train=True, rgb=args.rgb), batch_size=args.batch_size,
                shuffle=True, num_workers=args.workers, worker_init_fn=seed_worker,
                generator=torch.Generator().manual_seed(args.seed), persistent_workers=args.workers > 0, drop_last=False)
    else:
        if args.oversample_column:
            weights = v9_segmentation.oversample_weights(splits["train"], args.oversample_column, args.oversample_below, args.oversample_factor)
            sampling_report = {"column": args.oversample_column, "below": args.oversample_below, "factor": args.oversample_factor,
                               "rows_oversampled": sum(w > 1 for w in weights), "rows": len(weights)}
            sampler = torch.utils.data.WeightedRandomSampler(weights, num_samples=len(weights), replacement=True,
                                                             generator=torch.Generator().manual_seed(args.seed))
            loader = DataLoader(SegmentationSet(splits["train"], args.size, train=True, rgb=args.rgb), batch_size=args.batch_size,
                sampler=sampler, shuffle=False, num_workers=args.workers, worker_init_fn=seed_worker,
                persistent_workers=args.workers > 0, drop_last=False)
        else:
            loader = DataLoader(SegmentationSet(splits["train"], args.size, train=True, rgb=args.rgb), batch_size=args.batch_size,
                shuffle=True, num_workers=args.workers, worker_init_fn=seed_worker, generator=torch.Generator().manual_seed(args.seed),
                persistent_workers=args.workers > 0, drop_last=False)
        dice_ce = DiceCELoss(to_onehot_y=True, softmax=True)
        if args.boundary_loss_weight:
            criterion = lambda logits, masks: dice_ce(logits, masks) + args.boundary_loss_weight * v9_segmentation.boundary_loss(logits, masks)
        else:
            criterion = dice_ce
    # Protocol runs load the select half once, in-process, and reuse those batches every epoch. The loader is not persistent,
    # so on Windows every epoch started a fresh worker pool that re-imports torch and MONAI: about 85 s of idle GPU per epoch
    # under the guard, for under 1 s of loading. Validation has no augmentation, but standardise() rounds differently with
    # more than one intra-op thread (DataLoader workers use one), so the batches are built with one thread: that reproduces
    # the worker batches bit for bit. The default path is unchanged.
    val_workers = 0 if imb_protocol is not None else args.workers
    val_loader = DataLoader(SegmentationSet(splits["val"], args.size, train=False, rgb=args.rgb), batch_size=args.batch_size, num_workers=val_workers)
    if imb_protocol is not None:
        val_loader = single_thread_batches(val_loader)
    val_refs = references(splits["val"], args.size)
    imb_targets = imbalance.target_segments(imb_protocol) if imb_protocol is not None else []
    val_ids = [str(item["image_id"]) for item in splits["val"]]
    val_ref_map = dict(zip(val_ids, val_refs)) if imb_protocol is not None else {}
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = args.epochs * len(loader)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, total_steps=steps, pct_start=0.1) if steps > 10 else None
    # Protocol runs keep a (target-segment primary, foreground Dice) key: the protocol's tie rule.
    best_state, best_dice, best_epoch = None, ((-1.0, -1.0) if imb_protocol is not None else -1.0), -1
    patience = imbalance.stopping_patience(imb_protocol) if imb_protocol is not None else None
    resolution = imbalance.selection_resolution(imb_protocol) if imb_protocol is not None else None
    stopped_after = None
    history = []
    resume_path, start = run.child(RESUME_FILE), 1
    state = load_resume(resume_path, identity) if resuming else None
    if resuming and state is None:
        raise ValueError("RESUME_STATE_MISSING: the run directory has no resume.pt")
    if state is not None:
        model.load_state_dict(state["model"]); optimizer.load_state_dict(state["optimizer"])
        if scheduler is not None: scheduler.load_state_dict(state["scheduler"])
        best_state, best_dice, best_epoch, history = state["best_state"], state["best_dice"], state["best_epoch"], state["history"]
        restore_rng(state["rng"])
        start = state["epoch"] + 1
        run.log(event="resumed", resumed_after_epoch=state["epoch"], resume_saved_at=state.get("saved_at"),
                note="optimiser and schedule continue; the data order differs from an uninterrupted run")
    for epoch in range(start, args.epochs + 1):
        if patience is not None and best_epoch > 0 and (epoch - 1) - best_epoch >= patience:
            stopped_after = epoch - 1  # checked before training, so a resumed run applies the same rule
            run.log(event="early_stop", stopped_after_epoch=stopped_after, best_epoch=best_epoch, patience_epochs=patience)
            break
        model.train(); total, seen = 0.0, 0
        for images, masks in loader:
            images, masks = images.to(dev), masks.to(dev)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                loss = criterion(model(images).float(), masks)
            if not torch.isfinite(loss): raise ValueError("NONFINITE_SEGMENTATION_TRAINING_LOSS")
            loss.backward(); nn.utils.clip_grad_norm_(model.parameters(), 5, error_if_nonfinite=True); optimizer.step()
            if scheduler is not None: scheduler.step()
            total += float(loss.detach()) * len(images); seen += len(images)
        val_preds = predict_masks(model, val_loader, dev, tta)
        summary = summarise(val_preds, val_refs, classes, names, None)
        dice = summary["mean_foreground_dice_per_image"]
        if imb_protocol is not None:
            select_metrics = imbalance.evaluate_half(dict(zip(val_ids, val_preds)), val_ref_map, names, imb_targets)
            selection_score = imbalance.selection_primary(select_metrics)
            key = imbalance.selection_key(select_metrics, resolution)
            if key > tuple(best_dice):
                best_state, best_dice, best_epoch = copy.deepcopy({name: value.cpu() for name, value in model.state_dict().items()}), key, epoch
            record = {"epoch": epoch, "training_images": seen, "train_loss": total / seen, "validation_mean_dice": dice,
                      "selection_primary": selection_score, **epoch_memory(dev)}
        else:
            if dice > best_dice:
                best_state, best_dice, best_epoch = copy.deepcopy({name: value.cpu() for name, value in model.state_dict().items()}), dice, epoch
            record = {"epoch": epoch, "training_images": seen, "train_loss": total / seen, "validation_mean_dice": dice,
                      **epoch_memory(dev)}
        history.append(record); run.log(**record)
        save_resume(resume_path, identity, {"epoch": epoch, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                    "scheduler": scheduler.state_dict() if scheduler is not None else None, "best_state": best_state,
                    "best_dice": best_dice, "best_epoch": best_epoch, "history": history, "rng": rng_state()})
    model.load_state_dict(best_state)
    predictions = predict_masks(model, val_loader, dev, tta)
    groups = np.array([item["group_id"] for item in splits["val"]])
    validation = development_summary(predictions, val_refs, classes, names, groups, args.bootstrap)
    held_out = {"status": "NOT_EVALUATED"}
    if args.final_test:
        # Protected test rows are opened only now, after validation-only selection, exactly once. The marker makes an
        # interruption from here on unresumable without the owner's decision (a second pass would be a second look).
        mark_test_started(run.directory, {"best_epoch": best_epoch, "protocol_sha256": protocol_sha})
        test_rows = [row for row in all_rows if row["split"] == "test"]
        _names, test_items = (build_binary_masks(test_rows, cache, task.get("class_name", args.foreground_label or "foreground")) if binary
                              else build_masks(test_rows, cache))
        test_loader = DataLoader(SegmentationSet(test_items, args.size, train=False, rgb=args.rgb), batch_size=args.batch_size, num_workers=args.workers)
        test_predictions = predict_masks(model, test_loader, dev, tta)
        test_refs = references(test_items, args.size)
        held_out = development_summary(test_predictions, test_refs, classes, names, np.array([item["group_id"] for item in test_items]), args.bootstrap)
        held_out["interval_scope"] = "FINAL_HELD_OUT_TEST_EVALUATED_ONCE_UNDER_DECLARED_PROTOCOL"
        held_out["status"] = "EVALUATED_ONCE"
        test_dir = run.child("test-masks"); test_dir.mkdir(exist_ok=False)
        for item, mask in zip(test_items, test_predictions):
            Image.fromarray(mask).save(test_dir / (item["image_id"] + ".png"))
        if sha256_file(args.protocol) != protocol_sha:
            raise ValueError("PROTOCOL_CHANGED_DURING_RUN")
    checkpoint, checkpoint_sha = run.save_checkpoint({"kind": "semantic_segmenter", "arch": {"resnet18_unet": RESNET_UNET_ARCH, "resnet34_unet": RESNET_UNET_ARCH,
                 "convnext_tiny_unetpp": v9_segmentation.ARCH_NAME}.get(args.arch, "monai.networks.nets.UNet"),
        "arch_params": architecture, "state_dict": best_state, "classes": names, "input_size": args.size, "task_id": args.task_id,
        "dataset_version": prep["dataset_version"], "color": "rgb" if args.rgb else "gray", "foreground_label": foreground,
        "development_only": True, "evaluation_device": dev.type, "dataset_id": dataset["id"], "test_time_augmentation": tta})
    prediction_dir = run.child("validation-masks"); prediction_dir.mkdir(exist_ok=False)
    for item, mask in zip(splits["val"], predictions):
        Image.fromarray(mask).save(prediction_dir / (item["image_id"] + ".png"))
    report_payload = {"model_id": args.model_id, "run_id": run.run_id, "task_id": args.task_id,
        "dataset_id": dataset["id"], "dataset_version": prep["dataset_version"], "dataset_license": dataset["license"],
        "task_type": "segmentation", "classes": names, "foreground_label": foreground, "validation": validation,
        "selection": {"criterion": "select-half protocol primary (mean target-segment Dice)" if imb_protocol is not None else "reused validation mean foreground Dice",
                      "best_epoch": best_epoch}, "history": history,
        "checkpoint_sha256": checkpoint_sha, "held_out_test": held_out,
        "test_images_fitted_or_predicted": held_out.get("n_images", 0), "test_images_fitted": 0, "clinical_validation": False,
        "registry_promoted": False, "scheduler": "one_cycle" if scheduler else "constant_for_at_most_ten_steps",
        "source_content_audit": "NOT_COMPUTED_BY_THIS_COMMAND", "scope": "EXPLORATORY_DEVELOPMENT_NOT_INDEPENDENT_FINAL_EVIDENCE"}
    if imb_protocol is not None:
        final_select_metrics = imbalance.evaluate_half(dict(zip(val_ids, predictions)), val_ref_map, names, imb_targets)
        report_payload["imbalance"] = {
            "protocol_id": imb_protocol["protocol_id"],
            "protocol_sha256": imb_sha,
            "arm": imb_arm,
            "arm_options": imb_arm_opts,
            "partition": val_partition_counts,
            "confirm_half": "NOT_OPENED",
            "ce_class_weights": ce_weights,
            "sampling": sampling_report,
            "select_half_selection_primary": imbalance.selection_primary(final_select_metrics),
            "selection_key_at_best_epoch": list(best_dice),
            "early_stopping": {"patience_epochs": patience, "stopped_after_epoch": stopped_after, "best_epoch": best_epoch},
            "validation_loader_workers": val_workers,
            "validation_batches": "BUILT_ONCE_IN_PROCESS_WITH_ONE_INTRA_OP_THREAD",
            "select_half_targets": {
                label: {key: value for key, value in target.items() if key != "dice_on_reference_images"}
                for label, target in final_select_metrics["targets"].items()
            },
        }
    report_path = run.write_json("report.json", report_payload)
    card = run.write_text("model-card.md", f"# Development candidate: {args.display_name}\n\n"
        f"Model `{args.model_id}`; task `{args.task_id}`. Selected epoch {best_epoch} using reused development validation.\n\n"
        f"Validation mean foreground Dice: {validation['mean_foreground_dice_per_image']:.6f}. Model-grid distances use {args.size} by {args.size} pixels.\n\n"
        + (f"Final held-out test, scored once under the declared protocol: mean foreground Dice {held_out['mean_foreground_dice_per_image']:.6f} "
           f"on {held_out['n_images']} images.\n\n" if args.final_test else "No test prediction. ")
        + "No independent clinical qualification or automatic registry promotion. Dataset, annotation, patient identity and applicable rights require separate review.\n")
    preprocessing = run.write_json("preprocessing.json", {"input_size": args.size, "color": "rgb" if args.rgb else "gray",
        "resize": "bilinear", "normalization": "per-channel standardisation" if args.rgb else "per-image standardisation",
        "mask_restoration": "nearest neighbour to native image"})
    labels = run.write_json("labels.json", {"classes": names, "foreground_label": foreground, "task_target": task["target"],
        "mask_preparation": "source binary raster thresholded at 127" if binary else "source COCO polygons rasterised to class indices"})
    thresholds = run.write_json("thresholds.json", {"rule": "pixel argmax"})
    calibration = run.write_json("calibration.json", {"method": "NONE", "probabilities_clinically_calibrated": False})
    if any(sha256_file(Path(path)) != expected for path, expected in originals.items()):
        raise ValueError("ORIGINAL_SOURCE_OR_REGISTRY_CHANGED")
    run.candidate({"weights": checkpoint, "preprocessing": preprocessing, "labels": labels, "thresholds": thresholds,
        "calibration": calibration, "evaluation": report_path, "split_manifest": run.child("split-manifest.csv"), "model_card": card})
    run.log(event="development_complete", validation_mean_dice=validation["mean_foreground_dice_per_image"], registry_promoted=False)
    return 0


if __name__ == "__main__":
    from ml_training.process_exit import run
    run(main)  # an unhandled error ends the process at once (the 2026-11-20 malaria run failed and then hung)
