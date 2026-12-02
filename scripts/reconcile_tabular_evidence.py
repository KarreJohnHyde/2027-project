"""Reproduce preserved tabular checkpoints and repair their evaluation references.

The five affected entries keep their existing weights and research scope. New
reports reproduce the original exposed test rows, retaining duplicate-leakage
limitations. Original reports, checkpoints and input envelopes are preserved.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from scripts.review_model_evidence import json_file, local_path, sha256


def require_identity(actual, expected, reason):
    if actual != expected:
        raise ValueError(reason)


def write_json(path: Path, value: dict):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, allow_nan=False)
        handle.write("\n")


def reproduce(model: dict, name: str, spec: dict, output: Path) -> dict:
    import joblib
    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits
    from app.services.evaluation_metrics import evaluate_classification
    from app.services.tabular_inference import score_frame
    from ml_training import tabular
    from scripts.build_tabular_envelopes import envelope

    bundle = model["artifact_bundle"]
    checkpoint_path = local_path(ROOT, bundle["checkpoint_path"])
    require_identity(sha256(checkpoint_path), bundle["checkpoint_sha256"], "CHECKPOINT_HASH_MISMATCH")
    run = json_file(checkpoint_path.parent / "config.json")
    require_identity(run["model_id"], model["model_id"], "ORIGINAL_RUN_MODEL_MISMATCH")
    require_identity(run["config"]["seed"], tabular.SEED, "ORIGINAL_RUN_SEED_MISMATCH")
    predictions_path = local_path(ROOT, bundle["held_out_predictions_path"])
    with predictions_path.open(encoding="utf-8", newline="") as handle:
        stored = list(csv.DictReader(handle))
    features, truth, groups, target = spec["load"]()
    groups = groups.astype(str)
    dataset_version = hashlib.sha256(pd.util.hash_pandas_object(pd.concat([features, truth], axis=1), index=False).values.tobytes()).hexdigest()
    require_identity(dataset_version, bundle["dataset_version"], "DATASET_VERSION_MISMATCH")
    # These original runs predate duplicate-component grouping. Reconstruct that
    # recorded split and disclose any resulting leakage in the new report.
    parts = tabular.split(truth, groups)
    selected = parts == "test"
    require_identity(list(groups[selected]), [row["group"] for row in stored], "FROZEN_TEST_GROUP_ORDER_MISMATCH")
    y = truth[selected].to_numpy()
    require_identity(y.tolist(), [int(row["label"]) for row in stored], "FROZEN_TEST_LABEL_MISMATCH")
    checkpoint = joblib.load(checkpoint_path)
    numeric = checkpoint["pipeline"].named_steps["prepare"].transformers_[0][2]
    imputer = checkpoint["pipeline"].named_steps["prepare"].named_transformers_["numeric"].named_steps["impute"]
    medians = features.loc[parts == "train", numeric].apply(pd.to_numeric, errors="coerce").median().to_numpy(dtype=float)
    if not np.allclose(imputer.statistics_, medians, equal_nan=True):
        raise ValueError("ORIGINAL_DEVELOPMENT_PREPROCESSING_MISMATCH")
    with threadpool_limits(limits=1):
        live = score_frame(checkpoint, features[selected])
    recorded = np.array([float(row["probability_calibrated"]) for row in stored])
    max_error = float(np.max(np.abs(live - recorded)))
    if max_error > 0.0000005 + 1e-12:
        raise ValueError("ORIGINAL_SERVING_PARITY_FAILED")
    threshold = float(checkpoint["threshold"])
    content = io.StringIO()
    writer = csv.writer(content)
    writer.writerow(["y_true", "y_score", "group_id"])
    writer.writerows(zip(y, live, groups[selected]))
    evaluated = evaluate_classification(content.getvalue().encode(), threshold=threshold, rounds=200, seed=tabular.SEED)
    metrics = evaluated["metrics"]
    prevalence = float(truth[parts == "train"].mean())
    baseline = float(np.mean((y - prevalence) ** 2))
    source_path = local_path(ROOT, bundle["evaluation_report_path"])
    source = json_file(source_path)
    keys = pd.util.hash_pandas_object(pd.concat([features, truth], axis=1), index=False)
    partition_keys = {part: set(keys[parts == part]) for part in ("train", "val", "test")}
    shared = {part: int(keys[parts == part].isin(set.union(*(values for other, values in partition_keys.items() if other != part))).sum()) for part in partition_keys}
    limitations = list(dict.fromkeys(model.get("limitations", []) + source.get("limitations", [])))
    limitations.extend([
        "Original exposed test cohort reproduced using preserved weights and frozen thresholds. Independent external evaluation is required.",
        f"Original split has exact duplicate rows shared with another partition, counted by train/validation/test as {shared}.",
        "Original CSV probabilities use six decimals. Serving parity tolerance is 5e-7 plus 1e-12 numerical slack.",
    ])
    report = {
        "model_id": model["model_id"], "run_id": run["run_id"], "task_id": name,
        "task_type": "tabular_binary_classification", "target": target,
        "dataset": source["dataset"], "dataset_id": spec["dataset_id"], "dataset_version": dataset_version,
        "dataset_license": bundle["dataset_license"], "test_n": len(y), "test_groups": int(groups[selected].nunique()),
        "split_counts": {part: int((parts == part).sum()) for part in partition_keys},
        "split_method": "Original seeded patient-group split, reproduced against preserved prediction order and source labels",
        "duplicate_handling": {"rows_shared_with_other_partitions": shared, "status": "KNOWN_LEAKAGE" if any(shared.values()) else "NO_EXACT_CROSS_SPLIT_DUPLICATES_FOUND"},
        "evaluation_status": "REPRODUCED_EXPOSED_COHORT_RESEARCH_ONLY",
        "metrics": {"auroc": metrics["auroc"], "auprc": metrics["auprc_average_precision"],
                    "accuracy": metrics["accuracy"], "precision_ppv": metrics["precision_ppv"],
                    "sensitivity": metrics["sensitivity_recall"], "specificity": metrics["specificity"],
                    "brier": metrics["brier_score"], "brier_prevalence_baseline": baseline,
                    "brier_skill": 1 - metrics["brier_score"] / baseline,
                    "ece_10_bins": evaluated["calibration"]["expected_calibration_error"], "threshold": threshold},
        "confidence_intervals_95": evaluated["confidence_intervals_95"], "bootstrap": evaluated["bootstrap"],
        "classification_target": evaluated["classification_target"],
        "checkpoint": {"path": bundle["checkpoint_path"], "sha256": bundle["checkpoint_sha256"]},
        "held_out_predictions": bundle["held_out_predictions_path"], "limitations": limitations,
        "evidence_reconciliation": {"source_report_path": bundle["evaluation_report_path"], "source_report_sha256": sha256(source_path),
                                    "frozen_predictions_sha256": sha256(predictions_path), "max_probability_error": max_error,
                                    "original_development_imputer_verified": True, "new_training_runs": 0},
        "clinical_validation": False, "external_validation": False,
    }
    identifier = model["model_id"]
    report_path = output / f"{identifier}.json"
    envelope_path = output / f"{identifier}_input_envelope.json"
    write_json(report_path, report)
    write_json(envelope_path, envelope(name, spec, group_duplicates=False))
    card_path = output / f"{identifier}.md"
    card_path.write_text(f"# {model['display_name']}\n\nPreserved checkpoint `{bundle['checkpoint_sha256']}`.\n\nSource-bound reproduction is recorded in [{identifier}.json]({identifier}.json).\n\nEvaluation scope is an exposed public research cohort. Duplicate leakage and external evaluation requirements remain recorded in the report.\n", encoding="utf-8")
    return {"model_id": identifier, "report": report_path.relative_to(ROOT).as_posix(),
            "envelope": envelope_path.relative_to(ROOT).as_posix(), "envelope_sha256": sha256(envelope_path),
            "card": card_path.relative_to(ROOT).as_posix(), "threshold": threshold,
            "max_probability_error": max_error, "duplicate_overlap": shared}


def main():
    from ml_training import tabular
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT):
        parser.error("Choose a fresh output directory inside the workspace")
    registry_path = ROOT / "model_registry/models.json"
    before = registry_path.read_bytes()
    registry = json.loads(before)
    output.mkdir(parents=True, exist_ok=False)
    (output / "registry-before.json").write_bytes(before)
    specs = {spec["model_id"]: (name, spec) for name, spec in tabular.COHORTS.items()}
    repairs = []
    for model in registry["models"]:
        if model["model_id"] not in specs:
            continue
        bundle = model["artifact_bundle"]
        report = json_file(local_path(ROOT, bundle["evaluation_report_path"]))
        if report["checkpoint"]["sha256"] == bundle["checkpoint_sha256"]:
            continue
        name, spec = specs[model["model_id"]]
        repair = reproduce(model, name, spec, output)
        repairs.append(repair)
        bundle.update(evaluation_report_path=repair["report"], split_manifest_path=repair["report"],
                      input_envelope_path=repair["envelope"], input_envelope_sha256=repair["envelope_sha256"],
                      model_card_path=repair["card"], decision_thresholds={"positive": repair["threshold"]})
        print(json.dumps(repair), flush=True)
    if args.apply:
        require_identity(registry_path.read_bytes(), before, "REGISTRY_CHANGED_DURING_RECONCILIATION")
        newline = "\r\n" if b"\r\n" in before else "\n"
        data = (json.dumps(registry, indent=2, ensure_ascii=False) + "\n").replace("\n", newline).encode()
        with tempfile.NamedTemporaryFile(dir=registry_path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        try:
            os.replace(temporary, registry_path)
        finally:
            temporary.unlink(missing_ok=True)
    write_json(output / "repair-receipt.json", {"recorded_at": datetime.now(timezone.utc).isoformat(),
               "applied": args.apply, "repairs": repairs, "registry_before_sha256": hashlib.sha256(before).hexdigest(),
               "registry_after_sha256": sha256(registry_path), "weights_changed": False, "new_training_runs": 0,
               "clinical_validation": False})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
