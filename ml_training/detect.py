"""Object detection (Faster R-CNN, ResNet-50 FPN v2) on publisher-split datasets.

New training requires --development-only --output and a full source-content
receipt. Only train/validation targets are parsed for fitting and scoring.
Legacy inference/cross-check helpers remain available without behavioral changes.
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
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision.models.detection import FasterRCNN_ResNet50_FPN_V2_Weights, fasterrcnn_resnet50_fpn_v2
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
from torchvision.transforms import functional as F

from ml_training.common import (MODEL_CARDS, REPORTS, ROOT, Run, checkpoint_ref, cross_split_component_summary, device, load_resume, read_samples,
                                register_model, relative, save_resume, seed_worker, set_seed)
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / "backend"))
from app.services.evaluation_metrics import evaluate_detection  # noqa: E402  (same evaluator as the Validation Center)


def load_targets(rows: list[dict], label_format: str, category: str | None, yolo_classes: set[int] | None = None) -> list[dict]:
    """Per image: path, width, height and boxes [x1, y1, x2, y2] in pixels. ``yolo_classes`` keeps only those YOLO class
    ids (merged into the one detected class); None keeps every class."""
    annotations_by_file: dict[str, dict] = {}
    items = []
    for row in rows:
        with Image.open(row["path"]) as image:
            width, height = image.size
        boxes = []
        if label_format == "COCO":
            if row["annotation_file"] not in annotations_by_file:
                data = json.loads(Path(row["annotation_file"]).read_text(encoding="utf-8"))
                names = {item["id"]: item["name"] for item in data["categories"]}
                per_image: dict[int, list] = {}
                for annotation in data["annotations"]:
                    if category is None or names.get(annotation["category_id"]) == category:
                        x, y, w, h = annotation["bbox"]
                        per_image.setdefault(annotation["image_id"], []).append([x, y, x + w, y + h])
                annotations_by_file[row["annotation_file"]] = per_image
            boxes = annotations_by_file[row["annotation_file"]].get(int(row["image_id"]), [])
        else:  # YOLO: class cx cy w h, normalised
            if row["label_file"]:
                for line in Path(row["label_file"]).read_text(encoding="utf-8").splitlines():
                    parts = line.split()
                    if len(parts) < 5 or (yolo_classes is not None and int(float(parts[0])) not in yolo_classes):
                        continue
                    if len(parts) == 5:
                        _, cx, cy, w, h = map(float, parts)
                        boxes.append([(cx - w / 2) * width, (cy - h / 2) * height, (cx + w / 2) * width, (cy + h / 2) * height])
                    elif len(parts) >= 7 and len(parts) % 2 == 1:
                        # YOLO segmentation export: a polygon of normalised x, y points; its bounding box is the target.
                        xs, ys = [float(v) for v in parts[1::2]], [float(v) for v in parts[2::2]]
                        boxes.append([min(xs) * width, min(ys) * height, max(xs) * width, max(ys) * height])
        boxes = [[max(0.0, x1), max(0.0, y1), min(float(width), x2), min(float(height), y2)] for x1, y1, x2, y2 in boxes]
        boxes = [box for box in boxes if box[2] - box[0] >= 1 and box[3] - box[1] >= 1]
        items.append({**row, "width": width, "height": height, "boxes": boxes})
    return items


class DetectionSet(Dataset):
    def __init__(self, items: list[dict], train: bool, allow_flip: bool):
        self.items, self.train, self.allow_flip = items, train, allow_flip

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int):
        item = self.items[index]
        with Image.open(item["path"]) as image:
            tensor = F.to_tensor(image.convert("RGB"))
        boxes = torch.tensor(item["boxes"], dtype=torch.float32).reshape(-1, 4)
        if self.train:
            if self.allow_flip and torch.rand(1).item() < 0.5:
                tensor = tensor.flip(-1)
                width = tensor.shape[-1]
                boxes = torch.stack([width - boxes[:, 2], boxes[:, 1], width - boxes[:, 0], boxes[:, 3]], dim=1) if len(boxes) else boxes
            tensor = F.adjust_brightness(tensor, 0.9 + 0.2 * torch.rand(1).item())
            tensor = F.adjust_contrast(tensor, 0.9 + 0.2 * torch.rand(1).item())
        return tensor, {"boxes": boxes, "labels": torch.ones(len(boxes), dtype=torch.int64)}


def collate(batch):
    return tuple(zip(*batch))


def coco_reference(items: list[dict]) -> dict:
    images, annotations = [], []
    for image_id, item in enumerate(items, start=1):
        images.append({"id": image_id, "width": item["width"], "height": item["height"], "file_name": item["entry"]})
        for box in item["boxes"]:
            annotations.append({"id": len(annotations) + 1, "image_id": image_id, "category_id": 1, "iscrowd": 0,
                                "bbox": [box[0], box[1], box[2] - box[0], box[3] - box[1]], "area": (box[2] - box[0]) * (box[3] - box[1])})
    return {"images": images, "annotations": annotations, "categories": [{"id": 1, "name": "target"}]}


TARGET_LABEL = 1


@torch.no_grad()
def predict(model, items: list[dict], dev, batch_size: int = 4) -> list[list[dict]]:
    model.eval()
    outputs = []
    for start in range(0, len(items), batch_size):
        tensors = []
        for item in items[start:start + batch_size]:
            with Image.open(item["path"]) as image:
                tensors.append(F.to_tensor(image.convert("RGB")).to(dev))
        for result in model(tensors):
            # Training targets use label 1. Faster R-CNN never returns its background label 0, but a sigmoid-head detector
            # (RetinaNet) can, so only label-1 boxes count as target predictions. An output without labels is single-class.
            boxes, scores = result["boxes"].cpu(), result["scores"].cpu()
            keep = result["labels"].cpu() == TARGET_LABEL if "labels" in result else torch.ones(len(boxes), dtype=torch.bool)
            outputs.append([{"bbox": box.tolist(), "score": float(score)}
                            for box, score in zip(boxes[keep], scores[keep])])
    return outputs


def coco_results(predictions: list[list[dict]]) -> list[dict]:
    results = []
    for image_id, boxes in enumerate(predictions, start=1):
        for item in boxes:
            x1, y1, x2, y2 = item["bbox"]
            results.append({"image_id": image_id, "category_id": 1, "bbox": [x1, y1, x2 - x1, y2 - y1], "score": item["score"]})
    return results


def score(items: list[dict], predictions: list[list[dict]]) -> dict:
    results = coco_results(predictions)
    if not results:
        return {"metrics": {"map_50_95": 0.0, "ap_50": 0.0}, "detections": 0}
    return evaluate_detection(json.dumps(results).encode(), json.dumps(coco_reference(items)).encode())


def iou(a, b) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def operating_point(items: list[dict], predictions: list[list[dict]], threshold: float) -> dict:
    """Greedy one-to-one matching at IoU >= 0.5 above a score threshold."""
    tp = fp = fn = 0
    for item, boxes in zip(items, predictions):
        kept = sorted((box for box in boxes if box["score"] >= threshold), key=lambda box: -box["score"])
        unmatched = list(range(len(item["boxes"])))
        for box in kept:
            best = max(unmatched, key=lambda index: iou(box["bbox"], item["boxes"][index]), default=None)
            if best is not None and iou(box["bbox"], item["boxes"][best]) >= 0.5:
                tp += 1
                unmatched.remove(best)
            else:
                fp += 1
        fn += len(unmatched)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {"threshold": threshold, "tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def development_rows(rows: list[dict], *, enabled: bool, seed: int, max_train: int = 0, max_val: int = 0) -> list[dict]:
    """Exclude test rows before images/annotations load; cap development only."""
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
    """Compatibility CLI; new experiments use isolated development candidates."""
    from ml_training.detector_development import main as development_main
    return development_main(argv)


if __name__ == "__main__":
    sys.exit(main())
