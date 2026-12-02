"""Training support and validation confusion for chosen coronary SYNTAX segments (training and validation data only).

For each requested segment label (for example "10" and "16c"; labels are text, never numbers) it reports:
* training support: training images containing the segment and its reference pixel area, from the trainer's own
  class-index mask cache (`train_*.png` files only);
* validation behaviour of the registered checkpoint, run through the serving loader on the validation images with the
  trainer's evaluation preprocessing (greyscale, resize to the model size, whole-image standardisation, no test-time
  augmentation): per-image Dice (both-empty images not counted), images where the segment is predicted at all, and a
  confusion row: which label the model gave to the segment's reference pixels.

Held-out test data is never opened: only manifest rows whose split is train or val are used, and only mask-cache files
whose names start with "train_" or "val_" are read; the report records the counts of files opened per split. The 39
held-out evaluation records are not changed; this is a separate, dated diagnostic.

    python scripts/syntax_segment_support_report.py --segments 10 16c --json-out <file> --md-out <file>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "_derived" / "datasets" / "arcade-syntax-segmentation"
MODEL_ID = "angiography_syntax_segmenter"
RECORD = ROOT / "docs" / "validation" / "models" / f"{MODEL_ID}.json"
ALLOWED_SPLITS = ("train", "val")


def allowed_rows(manifest: Path) -> list[dict]:
    """Manifest rows of the training and validation splits only."""
    with manifest.open(encoding="utf-8") as handle:
        return [row for row in csv.DictReader(handle) if row["split"] in ALLOWED_SPLITS]


def mask_file(row: dict) -> Path:
    if row["split"] not in ALLOWED_SPLITS:
        raise PermissionError("HELD_OUT_SPLIT_REFUSED")
    return DATASET / "masks" / f"{row['split']}_{row['image_id']}.png"


def class_index(classes: list[str], label: str) -> int:
    """Class index of a segment label (text) in the trainer's order: index 0 is background, so the first class is 1."""
    if label not in classes:
        raise KeyError(f"SEGMENT_NOT_IN_MODEL: {label}")
    return classes.index(label) + 1


def support(rows: list[dict], indices: dict[str, int], opened: Counter) -> dict:
    import numpy as np
    from PIL import Image

    result = {label: {"images": 0, "pixels": 0} for label in indices}
    for row in rows:
        with Image.open(mask_file(row)) as image:
            mask = np.asarray(image)
        opened[row["split"]] += 1
        for label, index in indices.items():
            pixels = int((mask == index).sum())
            if pixels:
                result[label]["images"] += 1
                result[label]["pixels"] += pixels
    return result


def validation_behaviour(rows: list[dict], indices: dict[str, int], classes: list[str], size: int, opened: Counter) -> dict:
    import numpy as np
    import torch
    from PIL import Image
    from torchvision.transforms import InterpolationMode
    from torchvision.transforms import functional as TF

    sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
    from app.services import model_inference

    model = model_inference.get_model(MODEL_ID)
    network, payload, device = model_inference.load_model(model)
    if list(payload.get("classes", classes)) != classes:
        raise ValueError("CHECKPOINT_CLASS_ORDER_DIFFERS_FROM_THE_RECORD")
    stats = {label: {"dice": [], "reference_images": 0, "predicted_images": 0, "confusion": Counter()} for label in indices}
    with torch.inference_mode():
        for row in rows:
            with Image.open(row["path"]) as image:
                picture = TF.resize(image.convert("L"), [size, size], interpolation=InterpolationMode.BILINEAR)
            with Image.open(mask_file(row)) as image:
                reference = np.asarray(TF.resize(image, [size, size], interpolation=InterpolationMode.NEAREST), dtype=np.uint8)
            opened[row["split"]] += 1
            tensor = TF.to_tensor(picture)
            tensor = (tensor - tensor.mean()) / (tensor.std() + 1e-6)
            prediction = network(tensor[None].to(device)).float().argmax(1)[0].cpu().numpy().astype(np.uint8)
            for label, index in indices.items():
                p, r = prediction == index, reference == index
                if r.any():
                    stats[label]["reference_images"] += 1
                    stats[label]["confusion"].update({("background" if value == 0 else classes[value - 1]): int(count)
                                                      for value, count in zip(*np.unique(prediction[r], return_counts=True))})
                if p.any():
                    stats[label]["predicted_images"] += 1
                if p.any() or r.any():
                    stats[label]["dice"].append(float(2 * np.logical_and(p, r).sum() / (p.sum() + r.sum())))
    model_inference._resident_networks.clear()
    model_inference._load.cache_clear()
    out = {}
    for label, item in stats.items():
        total = sum(item["confusion"].values())
        out[label] = {"reference_images": item["reference_images"], "images_with_prediction": item["predicted_images"],
                      "scored_images": len(item["dice"]), "mean_dice": (sum(item["dice"]) / len(item["dice"])) if item["dice"] else None,
                      "reference_pixels": total,
                      "predicted_label_share_of_reference_pixels": {name: round(count / total, 4) for name, count in item["confusion"].most_common(6)}
                      if total else {}}
    return {"device": str(device), "checkpoint_sha256": model["artifact_bundle"]["checkpoint_sha256"], "segments": out}


def run(segments: list[str]) -> dict:
    if os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("REFUSED: set CUDA_VISIBLE_DEVICES=-1; this report must not compete with GPU training")
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    classes = [str(name) for name in record["classes"]]
    indices = {label: class_index(classes, label) for label in segments}
    rows = allowed_rows(DATASET / "samples.csv")
    train = [row for row in rows if row["split"] == "train"]
    val = [row for row in rows if row["split"] == "val"]
    opened: Counter = Counter()
    report = {
        "schema": "medtwin.syntax-segment-support.v1",
        "observed_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model_id": MODEL_ID, "dataset_version": record.get("dataset_version"),
        "manifest_sha256": hashlib.sha256((DATASET / "samples.csv").read_bytes()).hexdigest(),
        "segments": {label: {"class_index": index} for label, index in indices.items()},
        "training_support": support(train, indices, opened),
        "validation_reference_support": support(val, indices, opened),
        "validation_behaviour": validation_behaviour(val, indices, classes, int(record["config"]["size"]), opened),
    }
    report["files_opened_per_split"] = dict(opened)
    if set(opened) - set(ALLOWED_SPLITS):
        raise RuntimeError("HELD_OUT_SPLIT_OPENED")
    return report


def markdown(report: dict) -> str:
    lines = [f"# SYNTAX segment support and validation confusion ({report['observed_utc'][:10]})", "",
             f"Generated by `scripts/syntax_segment_support_report.py` for `{report['model_id']}` "
             f"(checkpoint SHA-256 `{report['validation_behaviour']['checkpoint_sha256'][:16]}…`, device {report['validation_behaviour']['device']}).",
             "Training and validation data only: files opened per split " + json.dumps(report["files_opened_per_split"]) + "; the held-out test "
             "split was not opened. The original held-out record (`docs/validation/models/angiography_syntax_segmenter.json`) is unchanged.", "",
             "| Segment | Class index | Training images (pixels) | Validation images with reference | Validation images predicted | "
             "Validation mean Dice (scored images) | Where the reference pixels went |",
             "|---|---|---|---|---|---|---|"]
    for label, item in report["segments"].items():
        train = report["training_support"][label]
        val = report["validation_behaviour"]["segments"][label]
        dice = "n/a" if val["mean_dice"] is None else f"{val['mean_dice']:.3f} ({val['scored_images']})"
        went = ", ".join(f"{name} {share:.1%}" for name, share in val["predicted_label_share_of_reference_pixels"].items())
        lines.append(f"| `\"{label}\"` | {item['class_index']} | {train['images']} ({train['pixels']:,}) | {val['reference_images']} | "
                     f"{val['images_with_prediction']} | {dice} | {went} |")
    lines += ["", "Dice convention as the trainer: an image where the segment is neither in the reference nor predicted is not scored.", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--segments", nargs="+", default=["10", "16c"])
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args(argv)
    report = run([str(label) for label in args.segments])
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    if args.md_out:
        args.md_out.write_text(markdown(report), encoding="utf-8")
    print(json.dumps({label: {"train_images": report["training_support"][label]["images"],
                              "val_mean_dice": report["validation_behaviour"]["segments"][label]["mean_dice"]} for label in args.segments}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
