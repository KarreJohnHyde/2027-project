"""Serving parity for a registered 2-D segmenter: the app's own inference path against the trainer's saved test masks.

    python scripts/check_segmenter_serving_parity.py --model-id gi_kvasir_seg_polyp_segmenter \
        --manifest artifacts/development/<run>/split-manifest.csv --output artifacts/<new dir>/parity.json

For every test row of the split manifest the registered checkpoint is loaded through app.services.model_inference
(hash-checked, the research gate evaluated), the image is opened with the app's raster reader and segmented with
`segment`, and the result is compared with the trainer's saved mask restored to source pixels the same way. It also
scores both against the publisher mask, so a parity gap shows up as a Dice difference, not only as pixel counts.
Reads the test rows the trainer already evaluated once; it fits nothing and changes no registry entry.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

BINARY_MASK_THRESHOLD = 127  # ml_training.segment.BINARY_MASK_THRESHOLD


def dice(prediction: np.ndarray, truth: np.ndarray) -> float:
    total = int(prediction.sum() + truth.sum())
    return 1.0 if total == 0 else 2.0 * int((prediction & truth).sum()) / total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--manifest", required=True, type=Path, help="split-manifest.csv of the run that produced the checkpoint")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=None, help="first N test rows only (smoke runs)")
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("OUTPUT_EXISTS: write parity results to a new path")

    from pycocotools import mask as coco_mask
    from app.services import model_inference
    from app.services.imaging_readers import open_raster

    model = model_inference.get_model(args.model_id)
    gate = model_inference.research_gate(model)
    bundle = model["artifact_bundle"]
    saved_dir = model_inference._resolve_artifact_path(bundle["held_out_predictions_path"])
    network, payload, device = model_inference.load_model(model)
    with args.manifest.open(encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["split"] == "test"]
    rows = rows[: args.limit] if args.limit else rows
    per_image = []
    for row in rows:
        image, _orientation = open_raster(Path(row["path"]))
        with image:
            output = model_inference.segment(network, payload, device, image)
            size = image.size
        served = np.zeros((size[1], size[0]), dtype=bool)
        for segment in output["segments"]:
            served |= coco_mask.decode({"size": segment["rle"]["size"], "counts": segment["rle"]["counts"].encode("ascii")}).astype(bool)
        with Image.open(saved_dir / f"{row['image_id']}.png") as saved_image:
            saved = model_inference.mask_to_source(np.asarray(saved_image), size) > 0
        with Image.open(row["mask_file"]) as truth_image:
            truth = np.asarray(truth_image.convert("L")) > BINARY_MASK_THRESHOLD
        differing = int((served != saved).sum())
        per_image.append({"image_id": row["image_id"], "pixels": int(served.size), "differing_pixels": differing,
                          "dice_served": round(dice(served, truth), 6), "dice_saved": round(dice(saved, truth), 6)})
    pixels = sum(item["pixels"] for item in per_image)
    differing = sum(item["differing_pixels"] for item in per_image)
    served_mean = float(np.mean([item["dice_served"] for item in per_image]))
    saved_mean = float(np.mean([item["dice_saved"] for item in per_image]))
    report = {
        "model_id": args.model_id, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "checkpoint_sha256": bundle["checkpoint_sha256"], "research_gate": gate, "device": str(device),
        "test_time_augmentation": payload.get("test_time_augmentation"), "numeric_precision": output["numeric_precision"] if per_image else None,
        "n_test": len(per_image), "images_identical": sum(item["differing_pixels"] == 0 for item in per_image),
        "pixel_agreement": round(1 - differing / pixels, 8) if pixels else None,
        "mean_dice_served": round(served_mean, 6), "mean_dice_saved_masks": round(saved_mean, 6),
        "mean_dice_difference": round(served_mean - saved_mean, 6),
        "largest_image_disagreement": max(per_image, key=lambda item: item["differing_pixels"] / item["pixels"]) if per_image else None,
        "scope": "Serving parity on the trainer's held-out test rows; not a new evaluation and not clinical validation.",
        "per_image": per_image,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("n_test", "images_identical", "pixel_agreement", "mean_dice_served",
                                                   "mean_dice_saved_masks", "mean_dice_difference", "device")}))
    print("research gate:", json.dumps(gate)[:400])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
