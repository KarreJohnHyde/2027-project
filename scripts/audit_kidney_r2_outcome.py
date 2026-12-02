"""Summarize the completed KiTS19 comparisons from their saved scores. No inference or image access."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUN = Path("artifacts/training/ct_kidney_tumour_segresnet_cpu_r2")
PREVIOUS = Path("artifacts/training/ct_kidney_tumour_segresnet-20261109/execution.json")
RESULT = Path("docs/validation/results/kits19-cpu-r2-registered-test-2026-11-26.json")


def read_record(path):
    source = path.read_bytes()
    return json.loads(source), hashlib.sha256(source).hexdigest()


def patients(report):
    test = report["held_out_test"]
    ids = {case["patient_id"] for case in test["cases"]}
    if (report["execution_status"] != "COMPLETE" or not all(isinstance(v, str) and v for v in ids)
            or not ids or len(ids) != len(test["cases"]) or len(ids) != test["patients"] or len(ids) != test["case_count"]):
        raise ValueError("The saved evaluation must contain exactly one row for every reported patient.")
    return ids


def tumour_score(record):
    ref, predicted = record["reference_voxels"], record["predicted_voxels"]
    dice, iou, volume = record["dice"], record["iou"], record["reference_ml"]
    if not all(type(v) is int and v >= 0 for v in (ref, predicted)) or not math.isfinite(volume) or volume < 0:
        raise ValueError("Invalid reference volume or voxel counts.")
    if not ref:
        return None
    if not (0 <= dice <= 1 and 0 <= iou <= 1):
        raise ValueError("Invalid recorded overlap score.")
    intersection = dice * (ref + predicted) / 2
    overlap = round(intersection)
    if (not math.isclose(intersection, overlap, rel_tol=0, abs_tol=1e-6) or overlap > min(ref, predicted)
            or not math.isclose(iou, overlap / (ref + predicted - overlap), rel_tol=0, abs_tol=1e-8)):
        raise ValueError("The published Dice, IoU and voxel counts do not resolve the same integer overlap.")
    return {"reference_ml": volume, "dice": dice, "iou": iou, "reference_voxels": ref,
            "predicted_voxels": predicted, "overlap_voxels": overlap, "voxel_sensitivity": overlap / ref}


def stratum(rows):
    if not rows:
        return {"patients": 0, "mean_dice": None, "patient_bootstrap_95ci": None,
                "micro_voxel_sensitivity": None, "patients_with_overlap": 0, "patients_with_zero_prediction": 0}
    scores = np.array([r["dice"] for r in rows])
    interval = None
    if len(scores) > 1:
        rng = np.random.default_rng(20261126)
        means = rng.choice(scores, (2000, len(scores)), replace=True).mean(axis=1)
        interval = np.quantile(means, [0.025, 0.975]).tolist()
    return {"patients": len(rows), "mean_dice": float(scores.mean()), "patient_bootstrap_95ci": interval,
            "micro_voxel_sensitivity": sum(r["overlap_voxels"] for r in rows) / sum(r["reference_voxels"] for r in rows),
            "patients_with_overlap": sum(r["overlap_voxels"] > 0 for r in rows),
            "patients_with_zero_prediction": sum(r["predicted_voxels"] == 0 for r in rows)}


def audit(root):
    current, current_hash = read_record(root / RUN / "execution.json")
    previous, previous_hash = read_record(root / PREVIOUS)
    marker, marker_hash = read_record(root / RUN / "test-started.json")
    registered, result_hash = read_record(root / RESULT)
    cohort, prior_cohort = patients(current), patients(previous)
    if current["dataset_id"] != previous["dataset_id"] or current["dataset_version"] != previous["dataset_version"]:
        raise ValueError("The source records do not identify the same dataset version.")
    checkpoint = current["checkpoint"]["sha256"]
    with (root / RUN / "best.pt").open("rb") as weights:
        observed = hashlib.file_digest(weights, "sha256").hexdigest()
    if (not checkpoint == observed == marker["checkpoint_sha256"] == registered["checkpoint_sha256_now"]
            or marker["best_epoch"] != current["selection"]["best_epoch"]):
        raise ValueError("The terminal report, evaluation marker, checkpoint and registered result must agree.")
    rows = []
    for index, case in enumerate(current["held_out_test"]["cases"], start=1):
        row = tumour_score(case["classes"]["2"])
        if row is not None:
            rows.append({"report_row": index, **row})
    full = stratum(rows)
    tumour = registered["renal_tumour_over_tumour_positive_patients"]
    if (len(rows) != tumour["n"] or not rows
            or not math.isclose(full["mean_dice"], tumour["mean_case_dice"], rel_tol=0, abs_tol=1e-10)):
        raise ValueError("The positive-reference Dice differs from the registered result.")
    return {"schema_version": 1, "candidate": current["model_id"], "checkpoint_sha256": checkpoint,
            "source_sha256": {"candidate_execution": current_hash, "previous_execution": previous_hash,
                              "test_start_marker": marker_hash, "registered_result": result_hash},
            "completed_epochs": len(current["epochs"]), "selected_epoch": marker["best_epoch"],
            "registry_mutation": current["model_registry_mutation"], "dataset_version": current["dataset_version"],
            "manifest_sha256": current["manifest_sha256"], "same_manifest_as_predecessor": current["manifest_sha256"] == previous["manifest_sha256"],
            "tested_patients": len(cohort), "previously_tested_patients": len(cohort & prior_cohort),
            "new_to_predecessor_test": len(cohort - prior_cohort), "reference_negative_excluded": len(cohort) - len(rows),
            "registered_gate": registered["gate"]["verdict"], "kidney": registered["kidney"],
            "renal_tumour": tumour, "positive_reference": full,
            "reference_at_most_4_ml": stratum([r for r in rows if r["reference_ml"] <= 4]),
            "reference_over_4_ml": stratum([r for r in rows if r["reference_ml"] > 4]),
            "positive_reference_rows": rows,
            "interpretation": "Descriptive strata of patient-level tumour masks on the previously evaluated dataset. "
                              "Negative reference masks are excluded. Voxel sensitivity uses the integer intersection "
                              "reconciled against both saved Dice and IoU. Lesion-level detection sensitivity is unmeasured. "
                              "Percentile intervals use 2,000 patient resamples and are exploratory, including in small strata."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New local JSON file")
    args = parser.parse_args()
    result = audit(ROOT)
    with args.output.open("x", encoding="utf-8") as destination:
        json.dump(result, destination, indent=2, allow_nan=False)
        destination.write("\n")
    print(json.dumps({key: result[key] for key in ("tested_patients", "previously_tested_patients", "reference_at_most_4_ml", "reference_over_4_ml")}))
