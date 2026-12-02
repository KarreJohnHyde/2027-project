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
  Mann-Whitney statistic (ties count one half).
- Confidence intervals: percentile bootstrap over images (cases), so correlated boxes in one image move together.
Metrics computed on data that selected a model or threshold are development estimates, not independent validation."""
from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

IOU_THRESHOLDS = tuple(round(0.5 + 0.05 * k, 2) for k in range(10))


def _ratio(numerator: float, denominator: float) -> float | None:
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
            "score_threshold": score_threshold}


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
