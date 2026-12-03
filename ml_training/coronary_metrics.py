"""Evaluation metrics for coronary angiography: vessel/segment masks, stenosis boxes and image-level calls.

Pure NumPy, no model code. Definitions (standard; every undefined value is None, never 0 or 1):
- Pixel metrics from the binary confusion counts: Dice = 2TP/(2TP+FP+FN), IoU = TP/(TP+FP+FN), sensitivity (recall)
  = TP/(TP+FN), precision = TP/(TP+FP), specificity = TN/(TN+FP), accuracy = (TP+TN)/all. When both masks are empty,
  Dice and IoU are undefined (None): an empty-empty pair says nothing about segmentation quality.
- Box IoU for [x1, y1, x2, y2] boxes. Detections are matched greedily by descending score to the unmatched reference
  box of highest IoU >= the threshold (COCO matching); unmatched detections are false positives, unmatched references
  false negatives.
- Region-level precision / recall / F1 at one IoU threshold and score threshold.
- Average precision: COCO-style 101-point interpolated precision over recall, single class; AP@0.5 and
  mAP@[0.50:0.95] (mean over IoU 0.50, 0.55, ..., 0.95).
- Image-level calls: an image is positive when it has a reference box; its score is its highest detection score.
  Sensitivity, specificity, accuracy, F1 and the 2x2 confusion matrix at a score threshold; ROC AUC by the
  Mann-Whitney statistic (ties count one half); PR AUC as the step-wise average precision of the ranking.
- AP by lesion size: COCO's small / medium / large ranges (box area < 32^2, 32^2-96^2, > 96^2 pixels) with
  pycocotools' ignore rules and 100 detections per image.
- False positives per image at a score threshold; FROC: lesion sensitivity at 1/8 to 8 mean false positives per
  image, and their mean.
- Calibration of probabilities: Brier score and expected calibration error (10 equal-width bins). Detector scores
  are not calibrated probabilities, so these describe the scores as given.
- Vessel masks (2-D): centreline Dice (clDice), 95th-percentile Hausdorff distance (HD95, MONAI convention) and
  recall on thin branches (reference centreline where the vessel radius is at most 2 pixels).
- Confidence intervals: percentile bootstrap over images (cases), so correlated boxes in one image move together.
Metrics computed on data that selected a model or threshold are development estimates, not independent validation."""
from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

IOU_THRESHOLDS = tuple(round(0.5 + 0.05 * k, 2) for k in range(10))


def _ratio(numerator: float | np.integer, denominator: float | np.integer) -> float | None:
    return None if denominator == 0 else float(numerator) / float(denominator)


def pixel_metrics(prediction: np.ndarray, reference: np.ndarray) -> dict:
    """Binary masks of one shape (any dimensionality)."""
    pred, ref = np.asarray(prediction, bool), np.asarray(reference, bool)
    if pred.shape != ref.shape:
        raise ValueError("MASK_SHAPE_MISMATCH")
    tp = int(np.count_nonzero(pred & ref)); fp = int(np.count_nonzero(pred & ~ref))
    fn = int(np.count_nonzero(~pred & ref)); tn = int(pred.size - tp - fp - fn)
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "dice": _ratio(2 * tp, 2 * tp + fp + fn), "iou": _ratio(tp, tp + fp + fn),
            "sensitivity": _ratio(tp, tp + fn), "precision": _ratio(tp, tp + fp), "specificity": _ratio(tn, tn + fp),
            "pixel_accuracy": _ratio(tp + tn, pred.size)}


def box_iou(a: Sequence[float], b: Sequence[float]) -> float:
    ax1, ay1, ax2, ay2 = map(float, a); bx1, by1, bx2, by2 = map(float, b)
    if ax2 <= ax1 or ay2 <= ay1 or bx2 <= bx1 or by2 <= by1:
        raise ValueError("DEGENERATE_BOX")
    w, h = max(0.0, min(ax2, bx2) - max(ax1, bx1)), max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = w * h
    return inter / ((ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter)


def match_image(boxes: Sequence[Sequence[float]], scores: Sequence[float], references: Sequence[Sequence[float]],
                iou_threshold: float = 0.5, score_threshold: float = 0.0) -> dict:
    """Greedy COCO-style matching for one image. Returns per-detection (score, is_true_positive) and counts."""
    order = sorted((i for i in range(len(boxes)) if scores[i] >= score_threshold), key=lambda i: -scores[i])
    used: set[int] = set()
    detections, ious = [], []
    for i in order:
        best, best_iou = None, iou_threshold
        for j, ref in enumerate(references):
            if j in used:
                continue
            iou = box_iou(boxes[i], ref)
            if iou >= best_iou:
                best, best_iou = j, iou
        if best is None:
            detections.append((float(scores[i]), False))
        else:
            used.add(best); ious.append(best_iou); detections.append((float(scores[i]), True))
    tp = len(used)
    return {"tp": tp, "fp": len(detections) - tp, "fn": len(references) - tp, "detections": detections, "matched_ious": ious}


def region_metrics(images: Sequence[dict], iou_threshold: float = 0.5, score_threshold: float = 0.5) -> dict:
    """images: [{"boxes", "scores", "references"}]. Region-level precision, recall, F1 and mean matched box IoU."""
    tp = fp = fn = 0
    ious: list[float] = []
    for image in images:
        m = match_image(image["boxes"], image["scores"], image["references"], iou_threshold, score_threshold)
        tp, fp, fn = tp + m["tp"], fp + m["fp"], fn + m["fn"]
        ious += m["matched_ious"]
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = None if precision is None or recall is None or precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1,
            "false_positives_per_image": _ratio(fp, len(images)),
            "mean_matched_box_iou": float(np.mean(ious)) if ious else None, "iou_threshold": iou_threshold, "score_threshold": score_threshold}


def average_precision(images: Sequence[dict], iou_threshold: float = 0.5) -> float | None:
    """COCO 101-point interpolated AP for one class over all detections (no score threshold)."""
    detections: list[tuple[float, bool]] = []
    total_references = 0
    for image in images:
        m = match_image(image["boxes"], image["scores"], image["references"], iou_threshold, score_threshold=-np.inf)
        detections += m["detections"]
        total_references += len(image["references"])
    if total_references == 0:
        return None
    detections.sort(key=lambda item: -item[0])
    hits = np.array([hit for _, hit in detections], dtype=float)
    tp, fp = np.cumsum(hits), np.cumsum(1 - hits)
    recall = tp / total_references
    precision = tp / np.maximum(tp + fp, np.finfo(float).eps)
    precision = np.maximum.accumulate(precision[::-1])[::-1] if precision.size else precision  # monotone envelope
    points = np.linspace(0, 1, 101)
    sampled = [float(precision[np.searchsorted(recall, r, side="left")]) if np.any(recall >= r) else 0.0 for r in points]
    return float(np.mean(sampled))


def mean_average_precision(images: Sequence[dict]) -> dict:
    per_threshold = {f"{t:.2f}": average_precision(images, t) for t in IOU_THRESHOLDS}
    values = [v for v in per_threshold.values() if v is not None]
    return {"ap_50": per_threshold["0.50"], "ap_75": per_threshold["0.75"],
            "map_50_95": float(np.mean(values)) if len(values) == len(IOU_THRESHOLDS) else None, "per_iou": per_threshold}


def roc_auc(scores: Sequence[float], labels: Sequence[bool]) -> float | None:
    s, y = np.asarray(scores, float), np.asarray(labels, bool)
    positives, negatives = s[y], s[~y]
    if positives.size == 0 or negatives.size == 0:
        return None
    greater = (positives[:, None] > negatives[None, :]).sum() + 0.5 * (positives[:, None] == negatives[None, :]).sum()
    return float(greater / (positives.size * negatives.size))


def image_level(images: Sequence[dict], score_threshold: float = 0.5) -> dict:
    """An image is positive when it has a reference box; its score is the highest detection score (0 if none)."""
    labels = [len(image["references"]) > 0 for image in images]
    scores = [max(image["scores"], default=0.0) for image in images]
    called = [score >= score_threshold for score in scores]
    tp = sum(c and y for c, y in zip(called, labels)); tn = sum(not c and not y for c, y in zip(called, labels))
    fp = sum(c and not y for c, y in zip(called, labels)); fn = sum(not c and y for c, y in zip(called, labels))
    sensitivity, precision = _ratio(tp, tp + fn), _ratio(tp, tp + fp)
    f1 = None if sensitivity is None or precision is None or sensitivity + precision == 0 else 2 * sensitivity * precision / (sensitivity + precision)
    return {"confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}, "sensitivity": sensitivity, "specificity": _ratio(tn, tn + fp),
            "precision": precision, "accuracy": _ratio(tp + tn, len(images)), "f1": f1, "roc_auc": roc_auc(scores, labels),
            "pr_auc": pr_auc(scores, labels), "score_threshold": score_threshold}


def bootstrap_ci(items: Sequence, statistic: Callable[[Sequence], float | None], resamples: int = 2000,
                 seed: int = 20261202, level: float = 0.95) -> tuple[float, float] | None:
    """Percentile bootstrap over items (images or cases). Resamples where the statistic is undefined are dropped;
    None when fewer than half the resamples are defined."""
    rng = np.random.default_rng(seed)
    n, values = len(items), []
    if n == 0:
        return None
    for _ in range(resamples):
        value = statistic([items[i] for i in rng.integers(0, n, n)])
        if value is not None:
            values.append(value)
    if len(values) < resamples / 2:
        return None
    alpha = (1 - level) / 2
    return float(np.quantile(values, alpha)), float(np.quantile(values, 1 - alpha))


AREA_RANGES = {"all": (0.0, 1e10), "small": (0.0, 32.0 ** 2), "medium": (32.0 ** 2, 96.0 ** 2), "large": (96.0 ** 2, 1e10)}
FROC_RATES = (0.125, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0)


def _area(box: Sequence[float]) -> float:
    return (float(box[2]) - float(box[0])) * (float(box[3]) - float(box[1]))


def _coco_match(boxes: Sequence[Sequence[float]], scores: Sequence[float], references: Sequence[Sequence[float]],
                iou_threshold: float, area_range: tuple[float, float], max_detections: int = 100) -> tuple[list[tuple[float, bool, bool]], int]:
    """pycocotools' evaluateImg for one image, one class and one area range (areas are box areas): a reference outside
    the range is ignored, a detection matched to an ignored reference is ignored, and so is an unmatched detection
    outside the range. Returns (score, matched, ignored) per detection and the number of kept references."""
    lo, hi = area_range
    ignored = [not lo <= _area(r) <= hi for r in references]
    ref_order = sorted(range(len(references)), key=lambda j: ignored[j])  # stable: kept references first
    taken = [False] * len(references)
    out = []
    for i in sorted(range(len(boxes)), key=lambda i: -scores[i])[:max_detections]:
        best_iou, match = min(iou_threshold, 1 - 1e-10), -1
        for position, j in enumerate(ref_order):
            if taken[position]:
                continue
            if match > -1 and not ignored[ref_order[match]] and ignored[j]:
                break
            iou = box_iou(boxes[i], references[j])
            if iou < best_iou:
                continue
            best_iou, match = iou, position
        if match == -1:
            out.append((float(scores[i]), False, not lo <= _area(boxes[i]) <= hi))
        else:
            taken[match] = True
            out.append((float(scores[i]), True, ignored[ref_order[match]]))
    return out, sum(not flag for flag in ignored)


def average_precision_in_range(images: Sequence[dict], iou_threshold: float = 0.5, area: str = "all") -> float | None:
    """COCO AP for one area range of AREA_RANGES. None when the range holds no reference box."""
    detections: list[tuple[float, bool]] = []
    total = 0
    for image in images:
        matched, kept = _coco_match(image["boxes"], image["scores"], image["references"], iou_threshold, AREA_RANGES[area])
        detections += [(score, hit) for score, hit, ignored in matched if not ignored]
        total += kept
    if total == 0:
        return None
    order = np.argsort([-score for score, _ in detections], kind="mergesort")
    hits = np.array([detections[k][1] for k in order], dtype=float)
    tp, fp = np.cumsum(hits), np.cumsum(1 - hits)
    recall, precision = tp / total, tp / (tp + fp + np.spacing(1))
    precision = np.maximum.accumulate(precision[::-1])[::-1] if precision.size else precision
    indices = np.searchsorted(recall, np.linspace(0, 1, 101), side="left")
    return float(np.mean([precision[k] if k < precision.size else 0.0 for k in indices]))


def average_precision_by_size(images: Sequence[dict]) -> dict:
    """COCO's APs / APm / APl (AP@[0.50:0.95] per lesion-size range) with AP@0.5 and the reference count per size."""
    out = {}
    for area in ("small", "medium", "large"):
        values = [average_precision_in_range(images, t, area) for t in IOU_THRESHOLDS]
        lo, hi = AREA_RANGES[area]
        out[area] = {"map_50_95": None if any(v is None for v in values) else float(np.mean([v for v in values if v is not None])),
                     "ap_50": values[0], "reference_boxes": sum(lo <= _area(r) <= hi for image in images for r in image["references"])}
    return out


def froc(images: Sequence[dict], iou_threshold: float = 0.5, rates: Sequence[float] = FROC_RATES) -> dict:
    """Lesion sensitivity at each mean number of false positives per image (over all score thresholds) and the mean
    of those sensitivities. None when there is no reference box."""
    detections: list[tuple[float, bool]] = []
    total = 0
    for image in images:
        detections += match_image(image["boxes"], image["scores"], image["references"], iou_threshold, score_threshold=-np.inf)["detections"]
        total += len(image["references"])
    if total == 0:
        return {"sensitivity_at": {str(r): None for r in rates}, "mean_sensitivity": None, "iou_threshold": iou_threshold}
    detections.sort(key=lambda item: -item[0])
    hits = np.array([hit for _, hit in detections], dtype=float)
    sensitivity, fp_per_image = np.cumsum(hits) / total, np.cumsum(1 - hits) / len(images)
    at = {str(r): float(sensitivity[fp_per_image <= r].max()) if np.any(fp_per_image <= r) else 0.0 for r in rates}
    return {"sensitivity_at": at, "mean_sensitivity": float(np.mean(list(at.values()))), "iou_threshold": iou_threshold}


def pr_auc(scores: Sequence[float], labels: Sequence[bool]) -> float | None:
    """Average precision of a ranking: sum over distinct score thresholds of (recall step) x precision."""
    s, y = np.asarray(scores, float), np.asarray(labels, bool)
    if not y.any():
        return None
    order = np.argsort(-s, kind="mergesort")
    s, y = s[order], y[order]
    last = np.r_[np.flatnonzero(np.diff(s)), s.size - 1]  # last index of each distinct score
    tp = np.cumsum(y)[last]
    return float(np.sum(np.diff(np.r_[0.0, tp / y.sum()]) * tp / (last + 1)))


def calibration(probabilities: Sequence[float], labels: Sequence[bool], bins: int = 10) -> dict:
    """Brier score and expected calibration error over equal-width probability bins."""
    p, y = np.asarray(probabilities, float), np.asarray(labels, float)
    if p.size == 0:
        return {"brier": None, "ece": None, "bins": bins}
    if np.any((p < 0) | (p > 1)) or not np.all(np.isfinite(p)):
        raise ValueError("PROBABILITIES_REQUIRED")
    index = np.minimum((p * bins).astype(int), bins - 1)
    ece = sum(abs(p[index == b].mean() - y[index == b].mean()) * np.count_nonzero(index == b) for b in range(bins) if np.any(index == b))
    return {"brier": float(np.mean((p - y) ** 2)), "ece": float(ece / p.size), "bins": bins}


def _two_d(prediction: np.ndarray, reference: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    pred, ref = np.asarray(prediction, bool), np.asarray(reference, bool)
    if pred.shape != ref.shape or pred.ndim != 2:
        raise ValueError("TWO_D_MASKS_OF_ONE_SHAPE_REQUIRED")
    return pred, ref


def cl_dice(prediction: np.ndarray, reference: np.ndarray) -> float | None:
    """Centreline Dice (Shit et al., CVPR 2021): harmonic mean of topology precision |skel(P) & R| / |skel(P)| and
    topology sensitivity |skel(R) & P| / |skel(R)|. None when either skeleton is empty."""
    from skimage.morphology import skeletonize
    pred, ref = _two_d(prediction, reference)
    skeleton_pred, skeleton_ref = skeletonize(pred), skeletonize(ref)
    precision = _ratio(np.count_nonzero(skeleton_pred & ref), np.count_nonzero(skeleton_pred))
    sensitivity = _ratio(np.count_nonzero(skeleton_ref & pred), np.count_nonzero(skeleton_ref))
    if precision is None or sensitivity is None:
        return None
    return 0.0 if precision + sensitivity == 0 else 2 * precision * sensitivity / (precision + sensitivity)


def hd95(prediction: np.ndarray, reference: np.ndarray, spacing: Sequence[float] | None = None) -> float | None:
    """95th-percentile Hausdorff distance between the mask surfaces (MONAI convention: the larger of the two directed
    95th percentiles), in pixels or in `spacing` units. None when either mask is empty."""
    from scipy.ndimage import (
        binary_erosion,
        distance_transform_edt,
        generate_binary_structure,
    )
    pred, ref = np.asarray(prediction, bool), np.asarray(reference, bool)
    if pred.shape != ref.shape:
        raise ValueError("MASK_SHAPE_MISMATCH")
    if not pred.any() or not ref.any():
        return None
    structure = generate_binary_structure(pred.ndim, 1)
    surface_pred = pred & ~binary_erosion(pred, structure, border_value=0)
    surface_ref = ref & ~binary_erosion(ref, structure, border_value=0)
    to_ref = distance_transform_edt(~surface_ref, sampling=spacing)[surface_pred]
    to_pred = distance_transform_edt(~surface_pred, sampling=spacing)[surface_ref]
    return float(max(np.percentile(to_ref, 95), np.percentile(to_pred, 95)))


def thin_branch_recall(prediction: np.ndarray, reference: np.ndarray, max_radius_px: float = 2.0) -> dict:
    """Recall on the reference centreline, split by local vessel radius (distance to background): thin branches
    (radius <= max_radius_px, mostly distal) and thicker vessels. None where a part is empty."""
    from scipy.ndimage import distance_transform_edt
    from skimage.morphology import skeletonize
    pred, ref = _two_d(prediction, reference)
    skeleton, radius = skeletonize(ref), distance_transform_edt(ref)
    thin, thick = skeleton & (radius <= max_radius_px), skeleton & (radius > max_radius_px)
    return {"thin_recall": _ratio(np.count_nonzero(thin & pred), np.count_nonzero(thin)),
            "thick_recall": _ratio(np.count_nonzero(thick & pred), np.count_nonzero(thick)),
            "thin_centreline_px": int(np.count_nonzero(thin)), "thick_centreline_px": int(np.count_nonzero(thick)),
            "max_radius_px": max_radius_px}
