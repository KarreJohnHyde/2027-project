"""Paired comparison of the registered stenosis detector and an Option B development run on one frozen cohort.

The cohort is the Option B validation rows that come from ARCADE's original validation file. No image in it was
fitted by either model: the registered detector trained on the original training file, and the Option B run on
Option B training rows. Both models chose their epoch on data that includes these images, so the comparison is
descriptive development evidence, not an independent test. Some cohort images sit in a near-duplicate component with
original-training images, which favours the registered detector; they are counted, and a sensitivity analysis repeats
the paired differences without them.

The primary analysis compares each model at its trained input size. Option B's saved validation predictions are
reused and the registered checkpoint is evaluated on CPU. An optional sensitivity analysis runs both checkpoints
on CPU at the same input size. Both analyses share the reference boxes, metric implementation, IoU thresholds and
paired component-level bootstrap. Each model keeps its validation-selected score cutoff for the operating-point
metrics. No test images or annotations are loaded. The output contains only aggregates and is never overwritten.

Usage: python -m scripts.compare_detectors_frozen_cohort --run <Option B run> --output <new .json file>
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml_training import coronary_metrics as cm
from ml_training.common import read_samples, sha256_file
from ml_training.detector_data import strict_targets
from scripts import analyze_detector_errors as ade
from scripts import evaluate_detector_validation as ev

MODEL_ID = "angiography_stenosis_detector"
COHORT_ANNOTATION_FILE = "val.json"  # ARCADE's original validation annotations
OPTION_B_EVIDENCE = ROOT / "docs/validation/protocols/evidence/arcade-stenosis-optionB-validation-metrics-2026-12-03.json"


def verify_option_b(run: Path, frozen: dict) -> dict:
    for name in ("report.json", "thresholds.json", "predictions-validation.json", "split-manifest.csv"):
        if sha256_file(run / name) != frozen["inputs_sha256"][name]:
            raise ValueError(f"OPTION_B_INPUT_HASH_MISMATCH:{name}")
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    if (report["model_id"] != MODEL_ID or report["run_id"] != frozen["run_id"]
            or report["checkpoint_sha256"] != frozen["checkpoint_sha256"]):
        raise ValueError("OPTION_B_RUN_IDENTITY_MISMATCH")
    return report


def cohort_rows(run_rows: list[dict], canonical_rows: list[dict]) -> list[dict]:
    """Option B validation rows from the original validation file, each confirmed as a validation (never training)
    image in the canonical manifest the registered detector was trained with."""
    canonical = {row["entry"]: row["split"] for row in canonical_rows}
    rows = [row for row in run_rows if row["split"] == "val" and Path(row["annotation_file"]).name == COHORT_ANNOTATION_FILE]
    wrong = [row["entry"] for row in rows if canonical.get(row["entry"]) != "val"]
    if wrong:
        raise ValueError(f"COHORT_IMAGE_NOT_CANONICAL_VALIDATION:{len(wrong)}")
    entries = {row["entry"] for row in rows}
    if any(row["split"] == "train" and row["entry"] in entries for row in run_rows):
        raise ValueError("COHORT_IMAGE_IN_OPTION_B_TRAINING")
    return rows


def registered_training_overlap(run_rows: list[dict], cohort: list[dict]) -> set[str]:
    """Cohort entries whose near-duplicate audit component also holds an image from the original training file, which
    the registered detector trained on. Such images favour the registered detector, so they are disclosed and a
    sensitivity analysis leaves them out."""
    training_components = {row["audit_component"] for row in run_rows if row["canonical_split"] == "train"}
    return {row["entry"] for row in cohort if row["audit_component"] in training_components}


def detection_sizes(images: list[dict], threshold: float) -> dict:
    """Size classes (COCO areas, native pixels) of the detections kept at the cutoff, beside those of the references."""
    kept = [box for image in images for box, score in zip(image["boxes"], image["scores"], strict=True) if score >= threshold]
    references = [box for image in images for box in image["references"]]
    return {"kept_detections": dict(Counter(ade.size_class(box) for box in kept)),
            "references": dict(Counter(ade.size_class(box) for box in references)),
            "kept_detection_side_px": ade.summary(((b[2] - b[0]) * (b[3] - b[1])) ** 0.5 for b in kept),
            "reference_side_px": ade.summary(((b[2] - b[0]) * (b[3] - b[1])) ** 0.5 for b in references)}


def summarise(images: list[dict], threshold: float) -> tuple[list[dict], dict]:
    records = ev.precompute(images, threshold)
    library = cm.mean_average_precision(images)
    point = {"ap_50": ev.ap_at(records, 0.5), "ap_75": ev.ap_at(records, 0.75), "map_50_95": ev.map_50_95(records)}
    for key, value in point.items():
        if value is not None and abs(value - library[key]) > 1e-12:
            raise AssertionError(f"POOLED_AP_DIVERGES_FROM_LIBRARY:{key}")
    return records, {**point, "score_threshold": threshold, **ev.region(records)}


def paired_differences(first: list[dict], second: list[dict], resamples: int, seed: int, groups: list[str] | None = None) -> dict:
    """first minus second, with a percentile bootstrap that resamples the same images for both models. With groups,
    whole groups (near-duplicate components) are resampled, so correlated images move together."""
    pairs = list(zip(first, second, strict=True))
    if groups is None:
        units = [[pair] for pair in pairs]
    else:
        clustered: dict[str, list] = {}
        for pair, group in zip(pairs, groups, strict=True):
            clustered.setdefault(group, []).append(pair)
        units = list(clustered.values())
    statistics = {"ap_50": lambda rs: ev.ap_at(rs, 0.5), "ap_75": lambda rs: ev.ap_at(rs, 0.75), "map_50_95": ev.map_50_95}
    out = {}
    for key, statistic in statistics.items():
        def difference(sample_units, statistic=statistic):
            sample = [pair for unit in sample_units for pair in unit]
            a, b = statistic([p[0] for p in sample]), statistic([p[1] for p in sample])
            return None if a is None or b is None else a - b
        value = difference(units)
        interval = cm.bootstrap_ci(units, difference, resamples=resamples, seed=seed)
        out[key] = {"value": value, "ci95": None if interval is None else {"low": interval[0], "high": interval[1]},
                    "interval_excludes_zero": None if interval is None else bool(interval[0] > 0 or interval[1] < 0)}
    return out


def checkpoint_predictions(checkpoint: Path, expected_hash: str, items: list[dict], min_size: int | None = None) -> tuple[list[list[dict]], dict]:
    import torch
    from torchvision.models.detection import fasterrcnn_resnet50_fpn_v2
    from torchvision.models.detection.faster_rcnn import FastRCNNPredictor

    from ml_training import detect

    data = checkpoint.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected_hash:
        raise ValueError("CHECKPOINT_HASH_MISMATCH")
    numpy_scalars = [np._core.multiarray.scalar, np.dtype, np.dtypes.Float64DType, np.dtypes.Float32DType]
    with torch.serialization.safe_globals(numpy_scalars):
        payload = torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)
    if payload.get("kind") != "object_detector":
        raise ValueError("CHECKPOINT_IS_NOT_A_DETECTOR")
    input_min = payload["min_size"] if min_size is None else min_size
    network = fasterrcnn_resnet50_fpn_v2(weights=None, weights_backbone=None, min_size=input_min, max_size=payload["max_size"])
    network.roi_heads.box_predictor = FastRCNNPredictor(network.roi_heads.box_predictor.cls_score.in_features, 2)
    network.load_state_dict(payload["state_dict"])
    predictions = detect.predict(network, items, torch.device("cpu"), batch_size=2)
    return predictions, {"checkpoint_sha256": digest, "min_size": input_min, "trained_min_size": payload["min_size"],
                         "max_size": payload["max_size"], "device": "cpu", "torch": torch.__version__}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resamples", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--matched-min-size", type=int, choices=(512, 768),
                        help="re-run both frozen checkpoints on CPU with this shared resize setting")
    args = parser.parse_args(argv)
    run = args.run
    frozen = json.loads(OPTION_B_EVIDENCE.read_text(encoding="utf-8"))
    report = verify_option_b(run, frozen)
    thresholds = json.loads((run / "thresholds.json").read_text(encoding="utf-8"))
    entry = next(m for m in json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"] if m["model_id"] == MODEL_ID)
    bundle = entry["artifact_bundle"]
    canonical_path = ROOT / bundle["split_manifest_path"]
    canonical_hash = sha256_file(canonical_path)
    if canonical_hash != report["canonical_manifest_sha256"]:
        raise ValueError("CANONICAL_MANIFEST_HASH_MISMATCH")
    run_rows = read_samples(run / "split-manifest.csv")
    rows = cohort_rows(run_rows, read_samples(canonical_path))
    label = report["label_definition"]
    items = strict_targets(rows, label["format"], label["category"], set(label["yolo_classes"]) if label["yolo_classes"] else None)
    overlap = registered_training_overlap(run_rows, rows)
    if (len(items), len(overlap)) != (47, 9):
        raise ValueError("FROZEN_COHORT_COUNTS_CHANGED")
    if args.matched_min_size is None:
        saved = {p["entry"]: p for p in json.loads((run / "predictions-validation.json").read_text(encoding="utf-8"))}
        option_b_predictions = [saved[i["entry"]]["boxes"] for i in items]
        option_b_run = {"predictions": "saved validation predictions of the selected epoch"}
    else:
        option_b_predictions, option_b_run = checkpoint_predictions(run / "model.pt", report["checkpoint_sha256"], items,
                                                                      args.matched_min_size)
    predictions, registered_run = checkpoint_predictions(ROOT / bundle["checkpoint_path"], bundle["checkpoint_sha256"],
                                                         items, args.matched_min_size)
    if args.matched_min_size is not None and option_b_run["max_size"] != registered_run["max_size"]:
        raise ValueError("MATCHED_PREPROCESSING_MAX_SIZE_MISMATCH")

    def align(predicted):
        return [{"boxes": [b["bbox"] for b in p], "scores": [b["score"] for b in p], "references": i["boxes"]}
                for p, i in zip(predicted, items, strict=True)]

    option_b, registered = align(option_b_predictions), align(predictions)
    thresholds_by_model = {"option_b": float(thresholds["chosen"]["threshold"]),
                           "registered": float(entry["artifact_bundle"]["decision_thresholds"]["display_score_threshold"])}
    option_b_training_components = {row["audit_component"] for row in run_rows if row["split"] == "train"}

    def compare(indices: list[int]) -> dict:
        images = {"option_b": [option_b[i] for i in indices], "registered": [registered[i] for i in indices]}
        records, models = {}, {}
        for name, subset in images.items():
            records[name], metrics = summarise(subset, thresholds_by_model[name])
            models[name] = {"metrics": metrics, "errors": ade.errors(subset, thresholds_by_model[name]),
                            "kept_detection_sizes": detection_sizes(subset, thresholds_by_model[name])}
        groups = [items[i]["audit_component"] for i in indices]
        return {"images": len(indices), "reference_boxes": sum(len(items[i]["boxes"]) for i in indices),
                "resampling_groups": len(set(groups)), "models": models,
                "difference_option_b_minus_registered": paired_differences(records["option_b"], records["registered"],
                                                                           args.resamples, args.seed, groups)}

    everything = list(range(len(items)))
    restricted = [i for i in everything if items[i]["entry"] not in overlap]
    payload = {
        "schema_version": "medtwin.detector-paired-comparison.v2", "status": "DESCRIPTIVE_PAIRED_COMPARISON_SELECTION_DATA_REUSED",
        "comparison_settings": "trained_input_sizes" if args.matched_min_size is None else "matched_input_sizes_cpu",
        "cohort": {"rule": "Option B validation rows from ARCADE's original val.json; canonical split 'val' for every image",
                   "images": len(items), "reference_boxes": sum(len(i["boxes"]) for i in items)},
        "training_exposure": {
            "registered": {"trained_on": "canonical split 'train' (ARCADE train.json)", "cohort_images_in_its_training": 0,
                           "cohort_images_near_duplicate_of_its_training": len(overlap),
                           "cohort_images_flagged_cross_split_duplicate": sum(1 for row in rows if row.get("cross_split_duplicate") == "1"),
                           "epoch_selected_on": "canonical validation split, which contains every cohort image"},
            "option_b": {"trained_on": "Option B training rows", "cohort_images_in_its_training": 0,
                         "cohort_images_near_duplicate_of_its_training": sum(1 for row in rows if row["audit_component"] in option_b_training_components),
                         "epoch_selected_on": "Option B validation, which contains every cohort image"},
            "patient_level": "not verifiable: ARCADE publishes no patient or study identifiers"},
        "models": {
            "option_b": {"run_id": report["run_id"], "checkpoint_sha256": report["checkpoint_sha256"],
                         **option_b_run,
                         "score_threshold": thresholds_by_model["option_b"], "score_threshold_source": "run thresholds.json (validation max F1)"},
            "registered": {"model_id": MODEL_ID, "status": entry.get("status"), **registered_run,
                           "score_threshold": thresholds_by_model["registered"],
                           "score_threshold_source": "registry decision_thresholds (validation max F1)"}},
        "full_cohort": compare(everything),
        "restricted_cohort": {"rule": "without images whose near-duplicate component holds an original-training image",
                              **compare(restricted)},
        "per_class": "one class (stenosis); the per-class result is the cohort result",
        "bootstrap": {"unit": "near-duplicate component (audit_component), paired", "resamples": args.resamples, "seed": args.seed,
                      "method": "percentile"},
        "inputs_sha256": {"option_b_predictions": sha256_file(run / "predictions-validation.json"),
                          "option_b_manifest": sha256_file(run / "split-manifest.csv"), "canonical_manifest": canonical_hash},
        "independent_validation": False, "held_out_test": "NOT_EVALUATED", "promotion": False, "registry_mutation": False,
        "code_sha256": {"this_script": sha256_file(Path(__file__)), "evaluate_detector_validation": sha256_file(Path(ev.__file__)),
                        "coronary_metrics": sha256_file(Path(cm.__file__))},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
    for name in ("full_cohort", "restricted_cohort"):
        part = payload[name]
        print(name, part["images"], json.dumps({m: {k: part["models"][m]["metrics"][k] for k in ("ap_50", "map_50_95")} for m in part["models"]}),
              json.dumps({k: v["ci95"] for k, v in part["difference_option_b_minus_registered"].items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
