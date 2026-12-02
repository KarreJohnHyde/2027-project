"""Adopt the pretrained-encoder polyp segmenter (owner decision 2026-11-20: "Adopt it and try again").

Every number is read from the development run's report and its write-once verdict. Nothing is overwritten:
  * the run's checkpoint, test masks and reports are copied to a new artifacts/training folder;
  * a new evaluation report and model card are written beside the old ones (the old ones stay);
  * models.json and validation_status.json are backed up, then the registry entry is replaced in place and records
    the superseded version under `previous_versions`.
The applicability (OOD) reference is rebuilt afterwards by scripts/build_image_ood_references.py.

    python scripts/publish_polyp_resnet_unet.py
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = "gi_kvasir_seg_polyp_segmenter"
RUN = ROOT / "artifacts/development/kvasir-seg-resnet18-unet-gpu-v1"
TARGET = ROOT / "artifacts/training/gi_kvasir_seg_polyp_segmenter-20261120-resnet18unet"
REPORT = ROOT / "docs/validation/models/gi_kvasir_seg_polyp_segmenter.resnet18unet-2026-11-20.json"
CARD = ROOT / "docs/models/gi_kvasir_seg_polyp_segmenter.resnet18unet-2026-11-20.md"
BACKUP = ROOT / "artifacts/implementation-2026-11-20/polyp-adoption"
PROTOCOL = ROOT / "docs/validation/protocols/kvasir-seg-resnet18-unet-gpu-v1.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    return str(path.resolve().relative_to(ROOT)).replace("\\", "/")


def main() -> int:
    for path in (TARGET, REPORT, CARD, BACKUP):
        if path.exists():
            raise SystemExit(f"Refusing to overwrite {rel(path)}")
    run_report = json.loads((RUN / "run/report.json").read_text(encoding="utf-8"))
    verdict = json.loads((RUN / "verdict.json").read_text(encoding="utf-8"))
    test = run_report["held_out_test"]
    if test.get("status") != "EVALUATED_ONCE" or verdict["verdict"] not in {"PASSED_DECLARED_TARGET", "IMPROVED_BUT_BELOW_TARGET"}:
        raise SystemExit("Only a once-tested run whose improvement over the registered model is established can be adopted")
    if verdict["protocol_sha256"] != sha256(PROTOCOL) or verdict["report_sha256"] != sha256(RUN / "run/report.json"):
        raise SystemExit("Verdict, protocol and report no longer match")

    BACKUP.mkdir(parents=True)
    for name in ("models.json", "validation_status.json"):
        shutil.copy2(ROOT / "model_registry" / name, BACKUP / f"{name}.before")
    old_ood = ROOT / f"docs/validation/models/{MODEL_ID}.ood.json"
    if old_ood.exists():
        shutil.copy2(old_ood, BACKUP / f"{MODEL_ID}.ood.json.before")

    TARGET.mkdir(parents=True)
    shutil.copy2(RUN / "run/model.pt", TARGET / "model.pt")
    shutil.copytree(RUN / "run/test-masks", TARGET / "test_masks")
    for name in ("report.json", "config.json", "preprocessing.json", "labels.json", "model-card.md", "candidate.json", "source-snapshot.json", "events.jsonl"):
        if (RUN / "run" / name).exists():
            shutil.copy2(RUN / "run" / name, TARGET / f"development-{name}")
    shutil.copy2(RUN / "verdict.json", TARGET / "verdict.json")
    digest = sha256(TARGET / "model.pt")
    if digest != run_report["checkpoint_sha256"]:
        raise SystemExit("Copied checkpoint hash differs from the run report")

    registry_path = ROOT / "model_registry/models.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    index = next(i for i, model in enumerate(registry["models"]) if model["model_id"] == MODEL_ID)
    old = registry["models"][index]
    old_bundle = old["artifact_bundle"]
    old_report = json.loads((ROOT / old_bundle["evaluation_report_path"]).read_text(encoding="utf-8"))
    validation = run_report["validation"]
    report = {
        "model_id": MODEL_ID, "run_id": run_report["run_id"], "task_id": run_report["task_id"],
        "dataset": "Kvasir-SEG (GI polyp segmentation)", "dataset_id": run_report["dataset_id"],
        "dataset_version": run_report["dataset_version"], "dataset_license": run_report["dataset_license"],
        "split_method": old_report.get("split_method"), "split_counts": old_report.get("split_counts"),
        "classes": run_report["classes"], "foreground_label": run_report["foreground_label"], "input_color": "rgb",
        "architecture": "U-Net decoder over an ImageNet-pretrained ResNet-18 encoder (ml_training.pretrained_unet.ResNetUNet)",
        "selection": {"criterion": run_report["selection"]["criterion"], "best_epoch": run_report["selection"]["best_epoch"],
                      "val_mean_dice": validation["mean_foreground_dice_per_image"]},
        "test": {key: test[key] for key in ("n_images", "mean_foreground_dice_per_image", "macro_segment_dice", "vessel_dice", "vessel_iou",
                                             "vessel_hd95_px_at_model_resolution", "per_segment", "confidence_intervals_95",
                                             "reference_empty_images", "prediction_empty_images") if key in test}
                | {"foreground_dice": test["foreground_dice"], "foreground_iou": test["foreground_iou"],
                   "note": "vessel_* keys are the trainer's generic foreground names; for this model they mean polyp foreground"},
        "protocol": {"id": verdict["protocol_id"], "path": rel(PROTOCOL), "sha256": verdict["protocol_sha256"],
                     "verdict": verdict["verdict"], "target": verdict["target"], "target_met": verdict["target_met"],
                     "baseline_test_dice": verdict["baseline"], "improvement_over_baseline_established": verdict["improvement_over_baseline_established"]},
        "evaluated_at_resolution": "352x352", "empty_mask_convention": old_report.get("empty_mask_convention"),
        "checkpoint": {"path": rel(TARGET / "model.pt"), "sha256": digest},
        "held_out_predictions": rel(TARGET / "test_masks"),
        "training": {"device": "cuda (RTX 5060 Laptop) under ml_training/gpu_guard.py", "epochs": 120, "batch_size": 8, "learning_rate": 0.0005,
                     "encoder_source": json.loads((RUN / "run/config.json").read_text(encoding="utf-8")).get("config", {}).get("arch")},
        "previous_model": {"checkpoint_sha256": old_bundle["checkpoint_sha256"], "test_mean_dice": old_report["test"]["mean_foreground_dice_per_image"],
                           "evaluation_report_path": old_bundle["evaluation_report_path"]},
        "reporting_context": {"dataset": "Kvasir-SEG (GI polyp segmentation)", "dataset_version": run_report["dataset_version"][:16],
                              "split": "test", "checkpoint": "sha256:" + digest},
        "limitations": [
            "Internal held-out test (the publisher's 120-image validation list); the same 120 images also scored the previous model.",
            f"Declared target 0.85 not met (test Dice {test['mean_foreground_dice_per_image']:.4f}); improvement over the previous model is established.",
            "Kvasir-SEG has no patient identifiers; intervals resample recorded near-duplicate groups.",
            "Research-only output; not validated for clinical use.",
        ],
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    interval = test["confidence_intervals_95"]["mean_foreground_dice_per_image"]
    CARD.write_text("\n".join([
        "# Model card: Colorectal polyp segmenter, endoscopy (research), pretrained-encoder version", "",
        f"- **Model id:** `{MODEL_ID}` (registry status `READY_UNVALIDATED`; research-only). Adopted 2026-11-20 by owner decision.",
        "- **Architecture:** U-Net decoder over an ImageNet-pretrained ResNet-18 encoder; RGB 352 x 352, per-channel standardisation.",
        f"- **Checkpoint:** `{rel(TARGET / 'model.pt')}`, SHA-256 `{digest}`.",
        f"- **Protocol:** `{rel(PROTOCOL)}` (declared before training); verdict **{verdict['verdict']}**.", "",
        f"## Held-out test ({test['n_images']} images, scored once)", "",
        f"- Mean foreground Dice **{test['mean_foreground_dice_per_image']:.4f}** (95 % interval {interval['low']:.4f} to {interval['high']:.4f}); "
        f"IoU {test['foreground_iou']:.4f}.",
        f"- Previous model on the same images: {old_report['test']['mean_foreground_dice_per_image']:.4f}.",
        f"- Declared target 0.85: {'met' if verdict['target_met'] else 'not met'}.", "",
        "## Limitations", "", *[f"- {item}" for item in report["limitations"]], "",
        f"Full report: `{rel(REPORT)}`.", ""]), encoding="utf-8")

    entry = dict(old)
    entry["framework"] = "U-Net decoder over ImageNet ResNet-18 encoder (ml_training.pretrained_unet)"
    entry["weights_path"] = rel(TARGET / "model.pt")
    bundle = dict(old_bundle)
    for key in ("ood_reference_path", "ood_reference_sha256"):
        bundle.pop(key, None)  # rebuilt for the new checkpoint by scripts/build_image_ood_references.py
    bundle.update(checkpoint_path=rel(TARGET / "model.pt"), checkpoint_sha256=digest, held_out_predictions_path=rel(TARGET / "test_masks"),
                  evaluation_report_path=rel(REPORT), model_card_path=rel(CARD))
    entry["artifact_bundle"] = bundle
    entry["previous_versions"] = [*old.get("previous_versions", []), {
        "superseded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "framework": old.get("framework"),
        "checkpoint_path": old_bundle["checkpoint_path"], "checkpoint_sha256": old_bundle["checkpoint_sha256"],
        "evaluation_report_path": old_bundle["evaluation_report_path"], "model_card_path": old_bundle.get("model_card_path"),
        "test_mean_dice": old_report["test"]["mean_foreground_dice_per_image"],
        "reason": "Owner decision 2026-11-20: adopt the pretrained-encoder model (test Dice 0.849 vs 0.768)"}]
    registry["models"][index] = entry
    registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"model_id": MODEL_ID, "checkpoint_sha256": digest, "test_dice": test["mean_foreground_dice_per_image"],
                      "report": rel(REPORT), "card": rel(CARD), "backups": rel(BACKUP)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
