"""Recheck existing EchoNet weights through current serving gates; never trains or registers.

The output is an isolated candidate and aggregate receipt. Restricted videos and
individual predictions are not copied. Reusing a development test slice is not
independent validation, even when the serving checks pass.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def candidate():
    from ml_training.echo_ef import task_entry
    from app.services import echo_inference, model_inference
    dataset, task = task_entry()
    report_path = ROOT / "docs/validation/models/echonet_ef_r2plus1d.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    reference_report = json.loads((ROOT / "docs/validation/models/echonet_ef_r2plus1d.ood.json").read_text(encoding="utf-8"))
    checkpoint = report["checkpoint"]
    if not task["training_eligible"] or dataset["license"].get("authorization_status") != "VERIFIED":
        raise ValueError("RESEARCH_DATA_AUTHORIZATION_REQUIRED")
    if sha(ROOT / checkpoint["path"]) != checkpoint["sha256"]:
        raise ValueError("CHECKPOINT_INTEGRITY_MISMATCH")
    if report["dataset_version"] != task["preparation"]["dataset_version"]:
        raise ValueError("DATASET_VERSION_MISMATCH")
    entry = {
        "model_id": report["model_id"], "display_name": "Ejection fraction from apical-4-chamber echo video (exploratory research)",
        "domain": "cardiology", "task": "video_regression", "anatomy": "heart", "framework": "torchvision r2plus1d_18",
        "adapter": "app.services.echo_inference", "source_repository": "medtwin/training", "dependency_environment": ".venv",
        "weights_path": checkpoint["path"], "device": "cuda_or_cpu", "supported_inputs": ["video/mp4", "video/x-msvideo"],
        "supported_modalities": ["ECHO"], "supported_classes": ["ejection_fraction_percent"], "status": "READY_UNVALIDATED",
        "validated": False, "research_inference": True, "inference_input": "echo_video",
        "limitations": report["limitations"] + ["One-epoch, 16-video development control; negative test R2. Not a reliable EF measurement or clinical model."],
        "artifact_bundle": {
            "dataset_version": report["dataset_version"], "dataset_license": dataset["license"]["name"],
            "split_manifest_path": Path(task["preparation"]["sample_manifest"]).relative_to(ROOT).as_posix(),
            "task_definition": task["target"], "label_definition": {"source": "FileList.csv EF", "unit": "percent"},
            "preprocessing_version": "echonet-112-clip32-period2-zscore-v1", "checkpoint_path": checkpoint["path"],
            "checkpoint_sha256": checkpoint["sha256"], "calibration": None, "decision_thresholds": None,
            "abstention_thresholds": None, "input_envelope": report["input_envelope"],
            "held_out_predictions_path": report["held_out_predictions"], "evaluation_report_path": report_path.relative_to(ROOT).as_posix(),
            "model_card_path": "docs/models/echonet_ef_r2plus1d.md", "ood_reference_path": reference_report["reference_path"],
            "ood_reference_sha256": reference_report["reference_sha256"],
        },
    }
    if not model_inference.research_gate(entry)["allowed"]:
        raise ValueError("RESEARCH_GATE_REFUSED")
    reference = model_inference.ood_reference(entry, echo_inference.FEATURE_VERSION)
    if reference["metadata"]["dataset_version"] != report["dataset_version"]:
        raise ValueError("APPLICABILITY_DATASET_MISMATCH")
    return entry


def reverify(output: Path, limit: int):
    from app.services import echo_inference as echo, model_inference
    if output.exists() or output.resolve().is_relative_to(ROOT / "public") or not 2 <= limit <= 128:
        raise ValueError("NEW_NONPUBLIC_OUTPUT_AND_BOUNDED_SAMPLE_COUNT_REQUIRED")
    entry = candidate(); bundle = entry["artifact_bundle"]
    manifest = ROOT / bundle["split_manifest_path"]
    with manifest.open(encoding="utf-8", newline="") as handle: rows = list(csv.DictReader(handle))
    groups = {}
    for row in rows:
        if row["group_id"] in groups and groups[row["group_id"]] != row["split"]:
            raise ValueError("SUBJECT_SPLIT_LEAKAGE")
        groups[row["group_id"]] = row["split"]
    selected = [row for row in rows if row["split"] == "test"][:limit]
    if len(selected) != limit: raise ValueError("REFERENCE_SAMPLE_COUNT_UNAVAILABLE")
    truth, predictions, failures = [], [], {}
    started = time.perf_counter()
    for row in selected:
        video = echo.read_video(Path(row["path"]))
        try:
            echo.check_video(video, bundle["input_envelope"])
            model_inference.check_echo_distribution(entry, video)
            result = model_inference.run_prepared(entry, video)
        except (echo.EchoInputError, model_inference.InferenceNotPermitted) as exc:
            # Fixed classification only; exception prose can contain source data.
            name = type(exc).__name__; failures[name] = failures.get(name, 0) + 1
            continue
        estimate = result["ef_percent"]
        if not np.isfinite(estimate) or not 0 <= estimate <= 100:
            raise ValueError("FINITE_BOUNDED_EF_REQUIRED")
        truth.append(float(row["ef"])); predictions.append(float(estimate))
    if len(predictions) < 2: raise ValueError("INSUFFICIENT_ACCEPTED_SERVING_OUTPUTS")
    truth = np.asarray(truth); predictions = np.asarray(predictions); error = predictions - truth
    denominator = float(np.sum((truth - truth.mean()) ** 2))
    receipt = {"schema_version": "medtwin.echo-reverification.v1", "status": "SERVING_PATH_EXECUTED",
               "checkpoint_sha256": bundle["checkpoint_sha256"], "split_manifest_sha256": sha(manifest),
               "evaluation_report_sha256": sha(ROOT / bundle["evaluation_report_path"]),
               "ood_reference_sha256": bundle["ood_reference_sha256"], "test_videos_attempted": len(selected),
               "accepted_by_both_gates": len(predictions), "refusals": failures,
               "metrics": {"mae": float(np.mean(np.abs(error))), "rmse": float(np.sqrt(np.mean(error ** 2))),
                           "r2": 1 - float(np.sum(error ** 2)) / denominator if denominator > 0 else None},
               "seconds": time.perf_counter() - started, "trained": False, "independent_validation": False,
               "clinical_activation": False, "registered_by_this_tool": False,
               "scope": "Repeated development subset; serving reproducibility only. Negative R2 is retained."}
    output.mkdir(parents=True, exist_ok=False)
    (output / "candidate.json").write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    (output / "verification.json").write_text(json.dumps(receipt, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=16)
    args = parser.parse_args()
    print(json.dumps(reverify(args.output, args.limit)))


if __name__ == "__main__": main()
