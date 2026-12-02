"""SYNTAX stage 1: SECONDARY descriptive comparison of finished arms on the SELECT half only.

    python scripts/syntax_stage1_secondary.py [--arms A0 A1 A2 A3]

Reads, per arm, the trainer's saved select-half predictions (run/validation-masks/*.png) and the matching cached reference
masks (run/mask-cache/val_*.png). Nothing is predicted, trained or re-run, and no confirmation-half file exists in those
folders. The script refuses if the two image sets differ or do not match the arm's recorded select-half size.

Per segment it reports reference support and prediction support (images where the segment is present), true-positive,
false-positive and false-negative IMAGES, and image-level precision and recall. These are descriptive analyses
added after the registered protocol; they do not change, and must not be used to change, the registered selection rule
(floor-to-0.01 mean target-segment Dice on the select half, intervention strictly above A0).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ARMS_ROOT = ROOT / "artifacts/development/syntax-imbalance-v1"
SEED = 20261122
TARGETS = ("10", "16c")


def _load(path: Path, size: tuple[int, int] | None = None) -> np.ndarray:
    with Image.open(path) as image:
        if size is not None and image.size != size:
            return np.asarray(image.resize(size, Image.Resampling.NEAREST), dtype=np.uint8)
        return np.asarray(image, dtype=np.uint8)


def arm_summary(arm: str) -> dict:
    run = ARMS_ROOT / f"{arm}-s{SEED}" / "run"
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    predictions = {p.stem: p for p in (run / "validation-masks").glob("*.png")}
    references = {p.stem.split("_", 1)[1]: p for p in (run / "mask-cache").glob("val_*.png")}
    select_n = (report.get("imbalance") or {}).get("partition", {}).get("select")
    if set(predictions) != set(references):
        raise SystemExit(f"{arm}: prediction and reference image sets differ")
    if select_n is not None and len(predictions) != select_n:
        raise SystemExit(f"{arm}: {len(predictions)} images, but the recorded select half has {select_n}")
    names = report["classes"]  # class index k + 1 -> names[k]
    per_segment: dict[str, dict[str, Any]] = {
        name: {"reference_images": 0, "predicted_images": 0, "tp_images": 0, "fp_images": 0, "fn_images": 0} for name in names}
    for image_id, pred_path in sorted(predictions.items()):
        pred = _load(pred_path)
        ref = _load(references[image_id], size=(pred.shape[1], pred.shape[0]))
        for k, name in enumerate(names, start=1):
            in_ref, in_pred = bool((ref == k).any()), bool((pred == k).any())
            row = per_segment[name]
            row["reference_images"] += in_ref
            row["predicted_images"] += in_pred
            row["tp_images"] += in_ref and in_pred
            row["fp_images"] += in_pred and not in_ref
            row["fn_images"] += in_ref and not in_pred
    for row in per_segment.values():
        tp, fp, fn = row["tp_images"], row["fp_images"], row["fn_images"]
        row["image_precision"] = tp / (tp + fp) if tp + fp else None
        row["image_recall"] = tp / (tp + fn) if tp + fn else None
    dice = {s["segment"]: s["mean_dice"] for s in report["validation"]["per_segment"]}
    imbalance = report.get("imbalance") or {}
    events = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    epochs = [e for e in events if "epoch" in e]
    return {
        "arm": arm, "images": len(predictions), "arm_options": imbalance.get("arm_options"),
        "registered_primary_unfloored": imbalance.get("select_half_selection_primary"),
        "registered_dice_per_segment": dice,
        "checkpoint_sha256": hashlib.sha256((run / "model.pt").read_bytes()).hexdigest(),
        "report_checkpoint_sha256": report["checkpoint_sha256"],
        "best_epoch": report["selection"]["best_epoch"], "epochs_completed": len(epochs),
        "stopped_after_epoch": (imbalance.get("early_stopping") or {}).get("stopped_after_epoch"),
        "registered_key": imbalance.get("selection_key_at_best_epoch"),
        "vessel_dice": report["validation"]["vessel_dice"],
        "mean_foreground_dice_per_image": report["validation"]["mean_foreground_dice_per_image"],
        "macro_segment_dice": report["validation"]["macro_segment_dice"],
        "targets": {name: {**per_segment[name], "mean_dice_registered_report": dice.get(name)} for name in TARGETS},
        "per_segment": per_segment,
    }


def _f(value, digits=3) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(arms: list[dict], minutes: dict[str, float]) -> str:
    """Tables only; the registered key is shown exactly as the trainer recorded it, everything else is secondary."""
    lines = ["### Registered selection quantities and run facts", "",
             "| Arm | Registered key (floored primary, foreground Dice per image) | Unfloored primary | Best epoch | Epochs run | "
             "Stopping | Guard minutes | `model.pt` SHA-256 |", "|---|---|---|---|---|---|---|---|"]
    for a in arms:
        key = a["registered_key"]
        stop = (f"early stop after epoch {a['stopped_after_epoch']} (patience 10)" if a["stopped_after_epoch"]
                else f"completed {a['epochs_completed']} epochs")
        lines.append(f"| {a['arm']} | ({key[0]:.2f}, {key[1]:.3f}) | {_f(a['registered_primary_unfloored'], 4)} | "
                     f"{a['best_epoch']} | {a['epochs_completed']} | {stop} | {minutes.get(a['arm'], 'n/a')} | "
                     f"`{a['checkpoint_sha256']}` |")
    lines += ["", "### Whole-image quantities (select half, 99 images)", "",
              "The mean foreground Dice per image is the registered tie-break (the key's second element); vessel Dice and "
              "macro segment Dice are secondary descriptive.", "",
              "| Arm | Vessel (foreground) Dice, secondary | Mean foreground Dice per image, registered tie-break | "
              "Macro segment Dice, secondary |", "|---|---|---|---|"]
    lines += [f"| {a['arm']} | {_f(a['vessel_dice'])} | {_f(a['mean_foreground_dice_per_image'])} | {_f(a['macro_segment_dice'])} |"
              for a in arms]
    lines += ["", "### Secondary descriptive: target segments 10 and 16c, image level", "",
              "| Arm | Segment | Reference images | Predicted images | TP images | FP images | FN images | Image precision | "
              "Image recall | Mean Dice (trainer's report) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for a in arms:
        for name, t in a["targets"].items():
            lines.append(f"| {a['arm']} | {name} | {t['reference_images']} | {t['predicted_images']} | {t['tp_images']} | "
                         f"{t['fp_images']} | {t['fn_images']} | {_f(t['image_precision'])} | {_f(t['image_recall'])} | "
                         f"{_f(t['mean_dice_registered_report'])} |")
    header = "| Segment | Reference images | " + " | ".join(f"{a['arm']} predicted (TP/FP/FN) | {a['arm']} Dice" for a in arms) + " |"
    lines += ["", "### Secondary descriptive: every segment, image level", "",
              "Dice is the trainer's per-segment mean over images where the segment is in the reference or the prediction.", "",
              header, "|" + "---|" * (2 + 2 * len(arms))]
    for name in arms[0]["per_segment"]:
        cells = [name, str(arms[0]["per_segment"][name]["reference_images"])]
        for a in arms:
            s = a["per_segment"][name]
            cells += [f"{s['predicted_images']} ({s['tp_images']}/{s['fp_images']}/{s['fn_images']})",
                      _f(a["registered_dice_per_segment"].get(name))]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--arms", nargs="+", default=["A0", "A1", "A2", "A3"])
    parser.add_argument("--out", type=Path, help="write UTF-8 JSON here instead of stdout")
    parser.add_argument("--markdown", type=Path, help="also write the comparison tables as UTF-8 Markdown here")
    args = parser.parse_args(argv)
    arms = [arm_summary(a) for a in args.arms if (ARMS_ROOT / f"{a}-s{SEED}" / "run" / "model.pt").exists()]
    if args.markdown:
        sys.path.insert(0, str(ROOT))
        from ml_training.syntax_stage_selection import ledger

        runs = ledger(ARMS_ROOT)["runs"]
        minutes = {a["arm"]: runs[f"{a['arm']}-s{SEED}"]["guard_minutes"] for a in arms if f"{a['arm']}-s{SEED}" in runs}
        args.markdown.write_text(render_markdown(arms, minutes), encoding="utf-8")
    text = json.dumps({"analysis": "SECONDARY_DESCRIPTIVE_NOT_THE_REGISTERED_SELECTION", "half": "select",
                       "confirm_half": "NOT_OPENED", "arms": arms}, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
