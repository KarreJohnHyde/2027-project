"""Error and geometry analysis of a finished detector run, on development rows only (training and validation).

It answers where a detector loses accuracy, as input to an improvement protocol:
- reference-box geometry per split;
- how well an anchor set fits the reference boxes at the model's input scale;
- each operating-point detection and missed box, by cause;
- localisation quality and systematic bias of the true positives (the AP50 against AP75 gap);
- the training against validation history.

The validation rows chose the run's epoch and score cutoff, so this is a reused-validation development analysis.
`strict_targets` refuses test rows; no model is loaded or run. The output holds aggregates only and is never
overwritten.

Usage: python -m scripts.analyze_detector_errors --run <development run directory> --output <new .json file>
"""
from __future__ import annotations

import argparse
import json
import math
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

SMALL, MEDIUM = 32 ** 2, 96 ** 2  # COCO area classes, native pixels
TORCHVISION_DEFAULT_ANCHORS = {"sizes": (32, 64, 128, 256, 512), "aspect_ratios": (0.5, 1.0, 2.0)}
# Small anchors proposed by the approval-gated protocol docs/validation/protocols/arcade-stenosis-highres-v9.json.
# The registered detector and the Option B run both use torchvision's default anchors.
SMALL_ANCHORS = {"sizes": (8, 16, 32, 64, 128), "aspect_ratios": (0.25, 0.5, 1.0, 2.0, 4.0)}


def size_class(box) -> str:
    area = (box[2] - box[0]) * (box[3] - box[1])
    return "small" if area < SMALL else "medium" if area < MEDIUM else "large"


def summary(values) -> dict | None:
    values = np.asarray(list(values), dtype=float)
    if values.size == 0:
        return None
    q = np.quantile(values, [0.05, 0.25, 0.5, 0.75, 0.95])
    return {"n": int(values.size), "mean": float(values.mean()), "min": float(values.min()), "p05": float(q[0]),
            "p25": float(q[1]), "median": float(q[2]), "p75": float(q[3]), "p95": float(q[4]), "max": float(values.max())}


def geometry(items: list[dict]) -> dict:
    boxes = [(item, box) for item in items for box in item["boxes"]]
    widths = [b[2] - b[0] for _, b in boxes]
    heights = [b[3] - b[1] for _, b in boxes]
    if any(not math.isfinite(size) or size <= 0 for size in widths + heights):
        raise ValueError("INVALID_DEVELOPMENT_BOX_GEOMETRY")
    border = sum(1 for item, b in boxes if b[0] <= 0.5 or b[1] <= 0.5 or b[2] >= item["width"] - 0.5 or b[3] >= item["height"] - 0.5)
    overlapping = sum(1 for item in items for i, a in enumerate(item["boxes"]) for b in item["boxes"][i + 1:] if cm.box_iou(a, b) >= 0.5)
    return {"images": len(items), "boxes": len(boxes), "boxes_per_image": summary(len(item["boxes"]) for item in items),
            "images_without_box": sum(1 for item in items if not item["boxes"]),
            "image_sizes": {f"{w}x{h}": n for (w, h), n in Counter((item["width"], item["height"]) for item in items).items()},
            "width_px": summary(widths), "height_px": summary(heights),
            "sqrt_area_px": summary(math.sqrt(w * h) for w, h in zip(widths, heights)),
            "aspect_ratio_w_over_h": summary(w / h for w, h in zip(widths, heights)),
            "size_class": dict(Counter(size_class(b) for _, b in boxes)),
            "min_side_below_8px": sum(1 for w, h in zip(widths, heights) if min(w, h) < 8),
            "touching_image_border": border, "same_image_pairs_iou_at_least_0_5": overlapping}


def polygon_area(points: list[float]) -> float:
    xs, ys = points[0::2], points[1::2]
    return abs(sum(xs[i] * ys[i - 1] - xs[i - 1] * ys[i] for i in range(len(xs)))) / 2


def annotation_consistency(rows: list[dict], category: str | None) -> dict:
    """Per COCO annotation of the given development rows: does the box equal its polygon's bounds, does the stored
    area equal the polygon area, and how much of the box does the polygon fill. Annotations of other images in the
    same files are skipped before any value is read, as strict_targets does."""
    selected: dict[str, set[int]] = {}
    for row in rows:
        if row["split"] not in {"train", "val"}:
            raise ValueError("ONLY_DEVELOPMENT_TARGETS_MAY_BE_PARSED")
        selected.setdefault(row["annotation_file"], set()).add(int(row["image_id"]))
    bound_diff, area_rel, fill, vertices = [], [], [], []
    polygons_per_annotation, attributes = Counter(), Counter()
    degenerate = 0
    for path, image_ids in selected.items():
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        names = {item["id"]: item["name"] for item in data["categories"]}
        for annotation in data["annotations"]:
            if annotation.get("image_id") not in image_ids:
                continue
            if category is not None and names.get(annotation["category_id"]) != category:
                continue
            polygons = annotation.get("segmentation") if isinstance(annotation.get("segmentation"), list) else []
            polygons_per_annotation[len(polygons)] += 1
            for key, value in (annotation.get("attributes") or {}).items():
                attributes[f"{key}={value}" if isinstance(value, (bool, int, str)) and len(str(value)) <= 24 else key] += 1
            if len(polygons) != 1 or len(polygons[0]) < 6:
                continue
            points = [float(v) for v in polygons[0]]
            xs, ys = points[0::2], points[1::2]
            x, y, w, h = (float(v) for v in annotation["bbox"])
            if not all(map(math.isfinite, [x, y, w, h, *points])) or w <= 0 or h <= 0 or len(points) % 2:
                raise ValueError("INVALID_DEVELOPMENT_ANNOTATION_GEOMETRY")
            bound_diff.append(max(abs(min(xs) - x), abs(min(ys) - y), abs(max(xs) - (x + w)), abs(max(ys) - (y + h))))
            area = polygon_area(points)
            if area:
                area_rel.append(abs(float(annotation["area"]) - area) / area)
            else:
                degenerate += 1
            fill.append(area / (w * h))
            vertices.append(len(xs))
    diffs = np.asarray(bound_diff)
    return {"annotations": sum(polygons_per_annotation.values()), "polygons_per_annotation": dict(polygons_per_annotation),
            "box_vs_polygon_bounds_max_abs_px": summary(diffs), "boxes_off_polygon_bounds_by_more_than_1px": int((diffs > 1).sum()),
            "stored_area_vs_polygon_area_relative_difference": summary(area_rel),
            "degenerate_polygons": degenerate,
            "polygon_fill_of_its_box": summary(fill), "polygon_vertices": summary(vertices),
            "attributes": dict(attributes)}


def input_scale(width: int, height: int, min_size: int, max_size: int) -> float:
    """torchvision GeneralizedRCNNTransform's resize factor."""
    return min(min_size / min(width, height), max_size / max(width, height))


def anchor_shapes(anchors: dict) -> list[tuple[float, float]]:
    """torchvision AnchorGenerator: for ratio r, height = size * sqrt(r) and width = size / sqrt(r)."""
    return [(size / math.sqrt(r), size * math.sqrt(r)) for size in anchors["sizes"] for r in anchors["aspect_ratios"]]


def shape_iou(w: float, h: float, aw: float, ah: float) -> float:
    inter = min(w, aw) * min(h, ah)
    return inter / (w * h + aw * ah - inter)


def anchor_coverage(items: list[dict], anchors: dict, min_size: int, max_size: int) -> dict:
    """Best centred-shape IoU of each reference box, at the model's input scale, with any anchor shape. torchvision's
    RPN labels an anchor positive at IoU >= 0.7 (and always keeps each box's best anchor), negative below 0.3."""
    shapes = anchor_shapes(anchors)
    best = []
    for item in items:
        scale = input_scale(item["width"], item["height"], min_size, max_size)
        for b in item["boxes"]:
            w, h = (b[2] - b[0]) * scale, (b[3] - b[1]) * scale
            best.append(max(shape_iou(w, h, aw, ah) for aw, ah in shapes))
    best = np.asarray(best)
    return {"anchors": {k: list(v) for k, v in anchors.items()}, "best_shape_iou": summary(best),
            "share_at_least_0_7": float((best >= 0.7).mean()), "share_at_least_0_5": float((best >= 0.5).mean()),
            "share_below_0_3": float((best < 0.3).mean())}


def classify_image(boxes, scores, references, threshold: float) -> dict:
    """Greedy IoU-0.5 matching exactly as coronary_metrics.match_image, recording which reference each detection
    took, then the cause of each unmatched detection and each missed reference."""
    order = sorted((i for i in range(len(boxes)) if scores[i] >= threshold), key=lambda i: -scores[i])
    used: dict[int, int] = {}
    pairs, fp_causes, best_fp_pairs = [], [], []
    for i in order:
        best, best_iou = None, 0.5
        for j, ref in enumerate(references):
            if j in used.values():
                continue
            iou = cm.box_iou(boxes[i], ref)
            if iou >= best_iou:
                best, best_iou = j, iou
        if best is not None:
            used[i] = best
            pairs.append((boxes[i], references[best], best_iou, scores[i]))
            continue
        overlaps = [cm.box_iou(boxes[i], ref) for ref in references]
        top = max(overlaps, default=0.0)
        cause = "duplicate" if top >= 0.5 else "localisation" if top >= 0.1 else "background"
        fp_causes.append((cause, scores[i]))
        if cause == "localisation":
            best_fp_pairs.append((boxes[i], references[int(np.argmax(overlaps))], top))
    missed = []
    kept = [i for i in range(len(boxes)) if scores[i] >= threshold]
    for j, ref in enumerate(references):
        if j in used.values():
            continue
        kept_iou = max((cm.box_iou(boxes[i], ref) for i in kept), default=0.0)
        any_iou = max((cm.box_iou(boxes[i], ref) for i in range(len(boxes))), default=0.0)
        cause = ("poorly_localised_detection_above_cutoff" if kept_iou >= 0.1 else
                 "found_only_below_cutoff" if any_iou >= 0.5 else
                 "weak_overlap_only_below_cutoff" if any_iou >= 0.1 else "no_detection_nearby")
        missed.append((cause, size_class(ref)))
    best_any = [max((cm.box_iou(b, ref) for b in boxes), default=0.0) for ref in references]
    return {"pairs": pairs, "fp": fp_causes, "localisation_fp_pairs": best_fp_pairs, "missed": missed, "best_any_iou": best_any}


def bias(pairs) -> dict | None:
    """Centre offset in units of reference width/height, and log size ratio (prediction over reference)."""
    if not pairs:
        return None
    dx = [((p[0] + p[2]) / 2 - (r[0] + r[2]) / 2) / (r[2] - r[0]) for p, r, *_ in pairs]
    dy = [((p[1] + p[3]) / 2 - (r[1] + r[3]) / 2) / (r[3] - r[1]) for p, r, *_ in pairs]
    lw = [math.log((p[2] - p[0]) / (r[2] - r[0])) for p, r, *_ in pairs]
    lh = [math.log((p[3] - p[1]) / (r[3] - r[1])) for p, r, *_ in pairs]
    return {"centre_offset_x_over_width": summary(dx), "centre_offset_y_over_height": summary(dy),
            "log_width_ratio": summary(lw), "log_height_ratio": summary(lh)}


def errors(images: list[dict], threshold: float) -> dict:
    results = [classify_image(i["boxes"], i["scores"], i["references"], threshold) for i in images]
    library = cm.region_metrics(images, 0.5, threshold)
    pairs = [p for r in results for p in r["pairs"]]
    if len(pairs) != library["tp"]:
        raise AssertionError("MATCHING_DIVERGES_FROM_CORONARY_METRICS")
    fp = [c for r in results for c in r["fp"]]
    missed = [m for r in results for m in r["missed"]]
    tp_by_size = Counter(size_class(p[1]) for p in pairs)
    refs_by_size = Counter(size_class(b) for i in images for b in i["references"])
    ious = np.asarray([p[2] for p in pairs])
    best_any = np.asarray([v for r in results for v in r["best_any_iou"]])
    fp_per_image = [len(r["fp"]) for r in results]
    return {
        "score_threshold": threshold, "tp": len(pairs), "fp": len(fp), "fn": len(missed),
        "false_positive_causes": dict(Counter(c for c, _ in fp)),
        "false_positive_cause_definitions": {"duplicate": "IoU >= 0.5 with a reference another detection already took",
                                             "localisation": "best IoU with any reference in [0.1, 0.5)",
                                             "background": "best IoU with every reference below 0.1"},
        "false_negative_causes": dict(Counter(c for c, _ in missed)),
        "false_negative_cause_definitions": {
            "poorly_localised_detection_above_cutoff": "a kept detection overlaps it with IoU in [0.1, 0.5)",
            "found_only_below_cutoff": "a detection under the score cutoff reaches IoU >= 0.5",
            "weak_overlap_only_below_cutoff": "only detections under the cutoff overlap it, with IoU in [0.1, 0.5)",
            "no_detection_nearby": "no detection at any score overlaps it with IoU >= 0.1"},
        "recall_by_size_at_iou_0_5": {s: {"tp": tp_by_size[s], "references": refs_by_size[s],
                                          "recall": tp_by_size[s] / refs_by_size[s] if refs_by_size[s] else None} for s in ("small", "medium", "large")},
        "missed_by_size": dict(Counter(s for _, s in missed)),
        "true_positive_iou": summary(ious),
        "true_positive_share_iou_at_least_0_75": float((ious >= 0.75).mean()) if ious.size else None,
        "true_positive_bias": bias(pairs),
        "localisation_false_positive_bias": bias([(p, r) for r in results for p, r, _ in r["localisation_fp_pairs"]]),
        "localisation_ceiling_any_score": {
            "unit": "each reference box: best IoU with any detection at any score",
            "share_at_least_0_5": float((best_any >= 0.5).mean()), "share_at_least_0_75": float((best_any >= 0.75).mean()),
            "best_iou": summary(best_any)},
        "false_positives_per_image": summary(fp_per_image), "images_without_false_positive": sum(1 for n in fp_per_image if n == 0),
        "true_positive_score": summary(p[3] for p in pairs), "false_positive_score": summary(s for _, s in fp),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    run = args.run
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    config = json.loads((run / "config.json").read_text(encoding="utf-8"))["config"]
    thresholds = json.loads((run / "thresholds.json").read_text(encoding="utf-8"))
    label = report["label_definition"]
    classes = set(label["yolo_classes"]) if label["yolo_classes"] else None
    rows = [row for row in read_samples(run / "split-manifest.csv") if row["split"] in {"train", "val"}]
    split_items = {split: strict_targets([r for r in rows if r["split"] == split], label["format"], label["category"], classes)
                   for split in ("train", "val")}
    predictions = json.loads((run / "predictions-validation.json").read_text(encoding="utf-8"))
    val = {item["entry"]: item for item in split_items["val"]}
    if sorted(p["entry"] for p in predictions) != sorted(val):
        raise ValueError("ONE_PREDICTION_LIST_PER_VALIDATION_IMAGE_REQUIRED")
    images = [{"boxes": [b["bbox"] for b in p["boxes"]], "scores": [b["score"] for b in p["boxes"]],
               "references": val[p["entry"]]["boxes"]} for p in predictions]
    min_size, max_size = int(config["min_size"]), int(config["max_size"])
    payload = {
        "schema_version": "medtwin.detector-error-analysis.v1", "status": "DEVELOPMENT_ANALYSIS_REUSED_VALIDATION",
        "model_id": report["model_id"], "run_id": report["run_id"], "checkpoint_sha256": report["checkpoint_sha256"],
        "inputs_sha256": {name: sha256_file(run / name) for name in
                          ("report.json", "config.json", "thresholds.json", "predictions-validation.json", "split-manifest.csv")},
        "training_configuration": {k: config.get(k) for k in ("initialization", "epochs", "batch_size", "lr", "min_size", "max_size", "allow_flip", "seed")},
        "augmentation_in_code": "brightness and contrast factors uniform in [0.9, 1.1]; horizontal flip only if allow_flip (off)",
        "geometry": {split: geometry(items) for split, items in split_items.items()},
        "annotation_consistency": {split: annotation_consistency([r for r in rows if r["split"] == split], label["category"])
                                   for split in ("train", "val")},
        "anchor_coverage": {split: {"torchvision_default": anchor_coverage(items, TORCHVISION_DEFAULT_ANCHORS, min_size, max_size),
                                    "small_anchors_proposed_highres_protocol": anchor_coverage(items, SMALL_ANCHORS, min_size, max_size)}
                            for split, items in split_items.items()},
        "validation_errors_at_operating_point": errors(images, float(thresholds["chosen"]["threshold"])),
        "history": report["history"], "selection": report["selection"],
        "independent_validation": False, "held_out_test": "NOT_EVALUATED", "promotion": False,
        "analysis_code_sha256": {"this_script": sha256_file(Path(__file__)), "coronary_metrics": sha256_file(Path(cm.__file__))},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, indent=2, allow_nan=False)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(body + "\n")
    e = payload["validation_errors_at_operating_point"]
    print(json.dumps({"tp": e["tp"], "fp": e["fp"], "fn": e["fn"], "fp_causes": e["false_positive_causes"],
                      "fn_causes": e["false_negative_causes"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
