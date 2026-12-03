"""Development metrics, with image-level bootstrap intervals, for a finished detector run's saved validation predictions.

The run's validation split selected its epoch and score cutoff, so every number here is a reused-validation
development estimate: optimistic, not independent validation, and never a basis for promotion. Only the run's
validation rows are parsed (`strict_targets` refuses any other split), and no model is loaded or run.

Usage: python -m scripts.evaluate_detector_validation --run <development run directory> --output <new .json file>
The output holds aggregates only (no per-image rows) and is never overwritten.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml_training import coronary_metrics as cm
from ml_training.common import read_samples, sha256_file
from ml_training.detector_data import strict_targets

SIZES = ("small", "medium", "large")


def _ap(scores: np.ndarray, hits: np.ndarray, total: int) -> float | None:
    """COCO 101-point AP of pooled detections, as coronary_metrics computes it (stable sort by descending score)."""
    if total == 0:
        return None
    order = np.argsort(-scores, kind="stable")
    hit = hits[order].astype(float)
    tp, fp = np.cumsum(hit), np.cumsum(1 - hit)
    recall, precision = tp / total, tp / np.maximum(tp + fp, np.finfo(float).eps)
    precision = np.maximum.accumulate(precision[::-1])[::-1] if precision.size else precision
    indices = np.searchsorted(recall, np.linspace(0, 1, 101), side="left")
    return float(np.mean([precision[k] if k < precision.size else 0.0 for k in indices]))


def _pairs(detections) -> tuple[np.ndarray, np.ndarray]:
    return np.array([d[0] for d in detections], float), np.array([bool(d[1]) for d in detections], bool)


def precompute(images: list[dict], threshold: float) -> list[dict]:
    """Per-image matches, computed once; a bootstrap resample then only pools the records it drew."""
    records = []
    for image in images:
        boxes, scores, refs = image["boxes"], image["scores"], image["references"]
        record = {"refs": len(refs), "max_score": max(scores, default=0.0), "iou": {}, "size": {}}
        for t in cm.IOU_THRESHOLDS:
            record["iou"][t] = _pairs(cm.match_image(boxes, scores, refs, t, score_threshold=-np.inf)["detections"])
        for area in SIZES:
            for t in cm.IOU_THRESHOLDS:
                matched, kept = cm._coco_match(boxes, scores, refs, t, cm.AREA_RANGES[area])
                record["size"][area, t] = (*_pairs([(s, hit) for s, hit, ignored in matched if not ignored]), kept)
        operating = cm.match_image(boxes, scores, refs, 0.5, threshold)
        record["tp"], record["fp"], record["fn"] = operating["tp"], operating["fp"], operating["fn"]
        records.append(record)
    return records


def _pool(records, key):
    scores = np.concatenate([r["iou"][key][0] for r in records]) if records else np.empty(0)
    hits = np.concatenate([r["iou"][key][1] for r in records]) if records else np.empty(0, bool)
    return scores, hits


def ap_at(records, t):
    scores, hits = _pool(records, t)
    return _ap(scores, hits, sum(r["refs"] for r in records))


def map_50_95(records):
    values = [ap_at(records, t) for t in cm.IOU_THRESHOLDS]
    return None if any(v is None for v in values) else float(np.mean(values))


def size_ap(records, area, thresholds):
    values = []
    for t in thresholds:
        parts = [r["size"][area, t] for r in records]
        scores = np.concatenate([p[0] for p in parts]) if parts else np.empty(0)
        hits = np.concatenate([p[1] for p in parts]) if parts else np.empty(0, bool)
        values.append(_ap(scores, hits, sum(p[2] for p in parts)))
    return None if any(v is None for v in values) else float(np.mean(values))


def region(records):
    tp, fp, fn = (sum(r[k] for r in records) for k in ("tp", "fp", "fn"))
    precision = None if tp + fp == 0 else tp / (tp + fp)
    recall = None if tp + fn == 0 else tp / (tp + fn)
    f1 = None if 2 * tp + fp + fn == 0 else 2 * tp / (2 * tp + fp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1,
            "false_positives_per_image": fp / len(records) if records else None}


def froc_mean(records):
    scores, hits = _pool(records, 0.5)
    total = sum(r["refs"] for r in records)
    if total == 0:
        return None
    order = np.argsort(-scores, kind="stable")
    hit = hits[order].astype(float)
    sensitivity, fppi = np.cumsum(hit) / total, np.cumsum(1 - hit) / len(records)
    return float(np.mean([sensitivity[fppi <= rate].max() if np.any(fppi <= rate) else 0.0 for rate in cm.FROC_RATES]))


def image_sensitivity(records, threshold):
    positives = [r for r in records if r["refs"] > 0]
    return None if not positives else sum(r["max_score"] >= threshold for r in positives) / len(positives)


def evaluate(images: list[dict], threshold: float, resamples: int = 2000, seed: int = 20261202) -> dict:
    """images: [{"boxes", "scores", "references"}] for the validation split; threshold: the run's chosen score cutoff."""
    records = precompute(images, threshold)
    point = {"ap_50": ap_at(records, 0.5), "ap_75": ap_at(records, 0.75), "map_50_95": map_50_95(records)}
    reference = cm.mean_average_precision(images)
    for key, value in point.items():  # the pooled implementation must equal the library on the full set
        if (value is None) != (reference[key] is None) or value is not None and abs(value - reference[key]) > 1e-12:
            raise AssertionError(f"POOLED_AP_DIVERGES_FROM_LIBRARY:{key}")
    by_size = cm.average_precision_by_size(images)
    for area in SIZES:
        pooled = size_ap(records, area, cm.IOU_THRESHOLDS); library = by_size[area]["map_50_95"]
        if (pooled is None) != (library is None) or pooled is not None and abs(pooled - library) > 1e-9:
            raise AssertionError(f"POOLED_SIZE_AP_DIVERGES_FROM_LIBRARY:{area}")
    froc = cm.froc(images)
    if froc["mean_sensitivity"] is not None and abs(froc_mean(records) - froc["mean_sensitivity"]) > 1e-12:
        raise AssertionError("POOLED_FROC_DIVERGES_FROM_LIBRARY")
    operating = cm.region_metrics(images, 0.5, threshold)
    if any(operating[k] != v for k, v in region(records).items() if k in ("tp", "fp", "fn")):
        raise AssertionError("POOLED_REGION_COUNTS_DIVERGE_FROM_LIBRARY")
    det_scores, det_hits = _pool(records, 0.5)
    positives = [len(image["references"]) > 0 for image in images]
    image_level = cm.image_level(images, threshold)

    def ci(statistic):
        interval = cm.bootstrap_ci(records, statistic, resamples=resamples, seed=seed)
        return None if interval is None else {"low": interval[0], "high": interval[1]}

    metrics = {
        "ap_50": {"value": point["ap_50"], "ci95": ci(lambda rs: ap_at(rs, 0.5))},
        "ap_75": {"value": point["ap_75"], "ci95": ci(lambda rs: ap_at(rs, 0.75))},
        "map_50_95": {"value": point["map_50_95"], "ci95": ci(map_50_95)},
        "ap_by_size": {area: {"map_50_95": {"value": by_size[area]["map_50_95"], "ci95": ci(lambda rs, a=area: size_ap(rs, a, cm.IOU_THRESHOLDS))},
                              "ap_50": {"value": by_size[area]["ap_50"], "ci95": ci(lambda rs, a=area: size_ap(rs, a, (0.5,)))},
                              "reference_boxes": by_size[area]["reference_boxes"]} for area in SIZES},
        "region_at_operating_point": {
            **{k: operating[k] for k in ("tp", "fp", "fn", "iou_threshold", "score_threshold", "mean_matched_box_iou")},
            **{k: {"value": operating[k], "ci95": ci(lambda rs, key=k: region(rs)[key])}
               for k in ("precision", "recall", "f1", "false_positives_per_image")}},
        "froc": {**froc, "mean_sensitivity": {"value": froc["mean_sensitivity"], "ci95": ci(froc_mean)}},
        "detection_score_calibration": {
            **cm.calibration(det_scores, det_hits), "unit": "each detection; event = true positive at IoU 0.5",
            "caveat": "Detector scores are not calibrated probabilities; no calibration was fitted."},
        "image_level": {
            "positive_images": sum(positives), "negative_images": len(positives) - sum(positives),
            "sensitivity": {"value": image_level["sensitivity"], "ci95": ci(lambda rs: image_sensitivity(rs, threshold))},
            "confusion_matrix": image_level["confusion_matrix"], "score_threshold": threshold,
            **({"not_estimable": {"specificity": "no negative validation image", "accuracy": "equals sensitivity without negatives",
                                  "roc_auc": "no negative validation image", "pr_auc": "trivially 1 without negatives",
                                  "brier_and_ece": "no negative validation image"}}
               if sum(positives) == len(positives) else
               {"specificity": image_level["specificity"], "accuracy": image_level["accuracy"], "f1": image_level["f1"],
                "roc_auc": image_level["roc_auc"], "pr_auc": image_level["pr_auc"]})},
    }
    return {"images": len(images), "reference_boxes": sum(len(i["references"]) for i in images),
            "detections": int(det_scores.size), "bootstrap": {"unit": "image", "resamples": resamples, "seed": seed, "method": "percentile"},
            "metrics": metrics}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resamples", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20261202)
    args = parser.parse_args(argv)
    run = args.run
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    thresholds = json.loads((run / "thresholds.json").read_text(encoding="utf-8"))
    label = report["label_definition"]
    predictions = json.loads((run / "predictions-validation.json").read_text(encoding="utf-8"))
    rows = [row for row in read_samples(run / "split-manifest.csv") if row["split"] == "val"]
    items = {item["entry"]: item for item in strict_targets(rows, label["format"], label["category"],
                                                            set(label["yolo_classes"]) if label["yolo_classes"] else None)}
    entries = [p["entry"] for p in predictions]
    if len(set(entries)) != len(entries) or set(entries) != set(items):
        raise ValueError("ONE_PREDICTION_LIST_PER_VALIDATION_IMAGE_REQUIRED")
    images = [{"boxes": [b["bbox"] for b in p["boxes"]], "scores": [b["score"] for b in p["boxes"]],
               "references": items[p["entry"]]["boxes"]} for p in predictions]
    threshold = float(thresholds["chosen"]["threshold"])
    result = evaluate(images, threshold, args.resamples, args.seed)
    trainer = report["validation"]["metrics"]
    payload = {
        "schema_version": "medtwin.detector-validation-metrics.v1",
        "status": "DEVELOPMENT_ESTIMATE_REUSED_VALIDATION",
        "model_id": report["model_id"], "run_id": report["run_id"], "checkpoint_sha256": report["checkpoint_sha256"],
        "inputs_sha256": {name: sha256_file(run / name) for name in
                          ("report.json", "thresholds.json", "predictions-validation.json", "split-manifest.csv")},
        "selection": report["selection"], "operating_point": "maximum reused-validation F1 (thresholds.json)",
        **result,
        "trainer_pycocotools_check": {"ap_50": trainer.get("ap_50"), "map_50_95": trainer.get("map_50_95"),
                                      "abs_difference_ap_50": None if trainer.get("ap_50") is None else abs(trainer["ap_50"] - result["metrics"]["ap_50"]["value"]),
                                      "abs_difference_map_50_95": None if trainer.get("map_50_95") is None else abs(trainer["map_50_95"] - result["metrics"]["map_50_95"]["value"])},
        "independent_validation": False, "held_out_test": "NOT_EVALUATED", "registry_mutation": False, "promotion": False,
        "clinical_use": False,
        "target_98_percent": {"ap_50_point_estimate_at_or_above": result["metrics"]["ap_50"]["value"] >= 0.98,
                              "map_50_95_point_estimate_at_or_above": result["metrics"]["map_50_95"]["value"] >= 0.98,
                              "qualified": False, "reason": "reused-validation development estimate; no independent test"},
        "metric_code_sha256": {"coronary_metrics": sha256_file(Path(cm.__file__)), "this_script": sha256_file(Path(__file__))},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
    print(json.dumps({k: payload["metrics"][k]["value"] for k in ("ap_50", "map_50_95")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
