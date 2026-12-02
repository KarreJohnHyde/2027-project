"""CPU development of portable classification heads on a frozen registered encoder.

Source weights, the sample manifest and research-use authorization are checked
before model construction. Only train/validation images enter feature extraction.
Candidate selection and calibration use validation data. Outputs remain separate
development artifacts and require an independent final evaluation for promotion.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import csv
import io
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from ml_training import classify
from ml_training.common import ROOT, bootstrap_ci, environment, git_revision, read_samples, sha256_file
from ml_training.authorization import require_training_authorization
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / "backend"))
from app.services import model_inference
from app.services.model_registry import _resolve_artifact_path
from app.services.evaluation_metrics import _auroc, evaluate_multiclass

REGULARIZATION = (0.01, 0.1, 1.0, 10.0)


def development_partitions(rows: list[dict], classes: list[str]) -> dict[str, list[dict]]:
    assignments = {}
    paths = {}
    for row in rows:
        if row.get("split") not in {"train", "val", "test"} or not row.get("group_id"):
            raise ValueError("COMPLETE_SPLIT_AND_GROUP_KEYS_REQUIRED")
        group, split = row["group_id"], row["split"]
        if assignments.setdefault(group, split) != split:
            raise ValueError("CROSS_SPLIT_GROUP_LEAKAGE")
        path = str(Path(row["path"]).resolve()).casefold()
        if paths.setdefault(path, split) != split:
            raise ValueError("CROSS_SPLIT_SOURCE_PATH_LEAKAGE")
    result = {name: [row for row in rows if row["split"] == name] for name in ("train", "val")}
    training_labels = {row["label"] for row in result["train"]}
    if training_labels != set(classes) or not result["val"]:
        raise ValueError("EVERY_DECLARED_CLASS_REQUIRES_TRAINING_SUPPORT_AND_VALIDATION_REQUIRED")
    if any(row["label"] not in classes for row in result["val"]):
        raise ValueError("VALIDATION_LABEL_OUTSIDE_DECLARED_ONTOLOGY")
    return result


def fit_heads(features: np.ndarray, labels: np.ndarray, train_n: int, classes: int) -> tuple[np.ndarray, np.ndarray, dict]:
    if features.ndim != 2 or len(features) != len(labels) or not np.isfinite(features).all() or not 0 < train_n < len(labels):
        raise ValueError("FINITE_MATCHED_TRAIN_AND_VALIDATION_FEATURES_REQUIRED")
    if set(labels[:train_n]) != set(range(classes)):
        raise ValueError("TRAINING_CLASS_SUPPORT_INCOMPLETE")
    scaler = StandardScaler().fit(features[:train_n])
    training = scaler.transform(features[:train_n])
    validation = scaler.transform(features[train_n:])
    comparisons = []
    winner = None
    with threadpool_limits(limits=2):
        for weighting in (None, "balanced"):
            for regularization in REGULARIZATION:
                head = LogisticRegression(C=regularization, class_weight=weighting, max_iter=2000, random_state=20261118)
                head.fit(training, labels[:train_n])
                prediction = head.predict(validation)
                f1 = classify.macro_f1(labels[train_n:], prediction, classes)
                accuracy = float(np.mean(labels[train_n:] == prediction))
                comparison = {"C": regularization, "class_weight": weighting, "validation_macro_f1": f1,
                              "validation_accuracy": accuracy, "iterations": head.n_iter_.tolist()}
                comparisons.append(comparison)
                rank = (f1, accuracy, -regularization, weighting is None)
                if winner is None or rank > winner[0]:
                    winner = (rank, head, comparison)
    head = winner[1]
    coefficients, intercept = head.coef_, head.intercept_
    if classes == 2:
        coefficients = np.vstack([np.zeros_like(coefficients), coefficients])
        intercept = np.r_[0.0, intercept]
    weights = coefficients / scaler.scale_[None, :]
    bias = intercept - weights @ scaler.mean_
    return weights.astype(np.float32), bias.astype(np.float32), {
        "selection": "VALIDATION_MACRO_F1_THEN_ACCURACY_THEN_SMALLER_C", "selected": winner[2], "comparisons": comparisons,
        "standardization_fitted_on": "train", "training_mean": scaler.mean_.tolist(), "training_scale": scaler.scale_.tolist(),
        "test_used_for_selection": False,
    }


def verify_content_audit(path: Path | None, manifest: Path, manifest_sha: str) -> dict:
    if path is None:
        return {"status": "NOT_PROVIDED"}
    audit = json.loads(path.read_text(encoding="utf-8"))
    relative = manifest.resolve().relative_to(ROOT).as_posix()
    match = next((entry for entry in audit.get("manifests", []) if entry.get("manifest") == relative), None)
    if not match or match.get("manifest_sha256") != manifest_sha or match.get("manifest_truncated") is not False:
        raise ValueError("COMPLETE_MATCHED_SOURCE_CONTENT_AUDIT_REQUIRED")
    byte_checks = match.get("bytes") or {}
    if byte_checks.get("checked") != (match.get("grouping") or {}).get("rows") or any(
        byte_checks.get(key) != 0 for key in ("missing_selected", "archive_members_not_opened", "deferred_by_budget", "hash_mismatches", "sampled_sha256_cross_split_duplicates")
    ):
        raise ValueError("SOURCE_BYTE_COVERAGE_OR_DUPLICATE_AUDIT_FAILED")
    return {"status": "COMPLETE_MANIFEST_BYTE_CHECK_PASSED", "path": str(path.resolve()), "sha256": sha256_file(path),
            "files_checked": byte_checks["checked"], "bytes_read": byte_checks["bytes_read"]}


def describe_predictions(truth, logits, classes, groups, temperature, rounds):
    probability = classify.softmax(logits, temperature)
    prediction = probability.argmax(1)
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["y_true", "y_pred", "group_id"])
    writer.writerows((classes[a], classes[b], group) for a, b, group in zip(truth, prediction, groups))
    result = evaluate_multiclass(stream.getvalue().encode(), rounds=rounds, seed=20261118, declared_labels=classes)
    result["metrics"]["macro_f1"] = classify.macro_f1(truth, prediction, len(classes))
    result["macro_f1_policy"] = "DECLARED_CLASSES_ZERO_FOR_UNDEFINED_CLASS_F1"
    for index, label in enumerate(classes):
        row = next(item for item in result["per_class"] if item["label"] == label)
        negative = truth != index
        row["specificity"] = float(np.mean(prediction[negative] != index)) if np.any(negative) else None
        row["auroc"] = _auroc((truth == index).astype(int), probability[:, index])
    result["metrics"].update(
        balanced_accuracy=classify.balanced_accuracy(truth, prediction, len(classes)),
        ece_15_bins=classify.expected_calibration_error(probability, truth),
        brier_multiclass=float(np.mean(np.sum((probability - np.eye(len(classes))[truth]) ** 2, axis=1))),
    )
    result["confidence_intervals_95"] = {
        "accuracy": bootstrap_ci(lambda ix: float(np.mean(truth[ix] == prediction[ix])), len(truth), groups, rounds=rounds, seed=20261118),
        "macro_f1": bootstrap_ci(lambda ix: classify.macro_f1(truth[ix], prediction[ix], len(classes)), len(truth), groups, rounds=rounds, seed=20261119),
    }
    result["interval_scope"] = "CONDITIONAL_POST_SELECTION_DEVELOPMENT_GROUP_BOOTSTRAP"
    return result, prediction, probability


def run(model_id: str, output: Path, *, batch_size: int = 16, threads: int = 2, rounds: int = 200, content_audit: Path | None = None) -> dict:
    if output.exists():
        raise ValueError("NEW_OUTPUT_DIRECTORY_REQUIRED")
    source = next((model for model in model_inference._load_registry()["models"] if model["model_id"] == model_id), None)
    if not source or source["task"] != "image_classification" or source.get("requires_clinical_features"):
        raise ValueError("REGISTERED_IMAGE_ONLY_CLASSIFIER_REQUIRED")
    gate = model_inference.research_gate(source)
    if not gate["allowed"]:
        raise PermissionError("SOURCE_RESEARCH_GATE_BLOCKED: " + ", ".join(gate["blockers"]))
    report = model_inference._report(source)
    dataset_id = report.get("dataset_id")
    rights = enforce_training_license({"dataset_id": dataset_id})
    require_training_authorization(model_id, dataset_id)
    bundle = source["artifact_bundle"]
    if bundle.get("preprocessing_version") != "rgb-resize114-centercrop-imagenetnorm-v1":
        raise ValueError("SUPPORTED_CLASSIFIER_PREPROCESSING_REQUIRED")
    checkpoint = _resolve_artifact_path(bundle["checkpoint_path"])
    manifest = _resolve_artifact_path(bundle["split_manifest_path"])
    manifest_sha = sha256_file(manifest)
    content_evidence = verify_content_audit(content_audit, manifest, manifest_sha)
    if sha256_file(checkpoint) != bundle["checkpoint_sha256"]:
        raise ValueError("SOURCE_CHECKPOINT_HASH_MISMATCH")
    payload = torch.load(checkpoint, map_location="cpu", weights_only=True)
    if payload.get("normalization") != {"mean": classify.MEAN, "std": classify.STD}:
        raise ValueError("CHECKPOINT_NORMALIZATION_MISMATCH")
    classes = payload["classes"]
    if classes != source["supported_classes"] or payload["dataset_version"] != bundle["dataset_version"]:
        raise ValueError("CHECKPOINT_ONTOLOGY_OR_DATASET_MISMATCH")
    partitions = development_partitions(read_samples(manifest), classes)
    rows = partitions["train"] + partitions["val"]
    train_n = len(partitions["train"])
    output.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(threads)
    registry_sha = sha256_file(ROOT / "model_registry/models.json")
    protocol = {"source_model_id": model_id, "source_checkpoint_sha256": bundle["checkpoint_sha256"], "manifest_sha256": manifest_sha,
                "dataset_id": dataset_id, "dataset_version": bundle["dataset_version"], "rights": rights,
                "partitions": {key: len(value) for key, value in partitions.items()},
                "selection": "VALIDATION_MACRO_F1_THEN_ACCURACY_THEN_SMALLER_C", "regularization": list(REGULARIZATION),
                "class_weights": [None, "balanced"], "encoder": "FROZEN_REGISTERED_CHECKPOINT", "device": "cpu", "threads": threads,
                "bootstrap_rounds": rounds, "test_images_opened": 0, "registry_promotion": False,
                "source_content_audit": content_evidence,
                "code_sha256": sha256_file(Path(__file__)), "source_registry_sha256": registry_sha,
                "git": git_revision(), "environment": {**environment(), "execution_device": "cpu"}}
    (output / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    started = time.monotonic()
    network = classify.build(payload["arch"], len(classes), pretrained=False).cpu().eval()
    network.load_state_dict(payload["state_dict"])
    head = network.fc if payload["arch"].startswith("resnet") else network.classifier[-1]
    original_weights = head.weight.detach().cpu().numpy().copy()
    original_bias = head.bias.detach().cpu().numpy().copy()
    head_prefix = "fc" if payload["arch"].startswith("resnet") else "classifier.1"
    if payload["arch"].startswith("resnet"):
        network.fc = nn.Identity()
    else:
        network.classifier[-1] = nn.Identity()
    transform = classify.transforms_for(payload["image_size"])[1]
    loader = DataLoader(classify.ImageSet(rows, classes, transform), batch_size=batch_size, num_workers=0)
    features, labels = classify.logits_for(network, loader, torch.device("cpu"))
    del network
    weights, bias, selection = fit_heads(features, labels, train_n, len(classes))
    validation_features, truth = features[train_n:], labels[train_n:]
    logits = validation_features @ weights.T + bias
    temperature = classify.fit_temperature(logits, truth)
    original_logits = validation_features @ original_weights.T + original_bias
    groups = np.array([row["group_id"] for row in partitions["val"]])
    baseline, base_prediction, _ = describe_predictions(truth, original_logits, classes, groups, payload.get("temperature", 1.0), rounds)
    candidate, prediction, probability = describe_predictions(truth, logits, classes, groups, temperature, rounds)
    state = copy.deepcopy(payload["state_dict"])
    state[head_prefix + ".weight"] = torch.from_numpy(weights)
    state[head_prefix + ".bias"] = torch.from_numpy(bias)
    candidate_payload = {**payload, "state_dict": state, "temperature": float(temperature), "development_only": True,
                         "source_checkpoint_sha256": bundle["checkpoint_sha256"], "head_refit": True, "evaluation_device": "cpu"}
    candidate_path = output / "candidate.pt"
    torch.save(candidate_payload, candidate_path)
    restored = classify.build(payload["arch"], len(classes), pretrained=False).cpu().eval()
    restored.load_state_dict(torch.load(candidate_path, map_location="cpu", weights_only=True)["state_dict"])
    parity_rows = partitions["val"][:batch_size]
    parity_loader = DataLoader(classify.ImageSet(parity_rows, classes, transform), batch_size=batch_size, num_workers=0)
    actual_logits, _ = classify.logits_for(restored, parity_loader, torch.device("cpu"))
    difference = float(np.max(np.abs(actual_logits - logits[:len(parity_rows)])))
    disagreements = int(np.sum(actual_logits.argmax(1) != logits[:len(parity_rows)].argmax(1)))
    if difference > 0.0001 or disagreements:
        raise ValueError("PORTABLE_CANDIDATE_PARITY_FAILED")
    (output / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    with (output / "predictions_validation.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["entry", "group_id", "y_true", "y_pred", "baseline_y_pred"] + [f"p_{name}" for name in classes])
        writer.writerows([row["entry"], row["group_id"], classes[y], classes[p], classes[b], *scores.tolist()]
                         for row, y, p, b, scores in zip(partitions["val"], truth, prediction, base_prediction, probability))
    if sha256_file(checkpoint) != bundle["checkpoint_sha256"] or sha256_file(manifest) != manifest_sha:
        raise ValueError("SOURCE_CHANGED_DURING_DEVELOPMENT")
    result = {"status": "DEVELOPMENT_COMPLETED_REQUIRES_INDEPENDENT_FINAL_EVALUATION", "source_model_id": model_id,
              "candidate_checkpoint_sha256": sha256_file(candidate_path), "baseline_validation": baseline, "candidate_validation": candidate,
              "validation_macro_f1_difference": candidate["metrics"]["macro_f1"] - baseline["metrics"]["macro_f1"],
              "class_support": {key: dict(Counter(row["label"] for row in value)) for key, value in partitions.items()},
              "seconds": time.monotonic() - started, "source_artifacts_unchanged": True, "test_images_opened": 0,
              "model_registry_mutation": False, "registry_unchanged": sha256_file(ROOT / "model_registry/models.json") == registry_sha,
              "portable_parity": {"validation_images": len(parity_rows), "max_logit_error": difference,
                                  "logit_atol": 0.0001, "argmax_disagreements": disagreements}, "clinical_validation": False,
              "limitations": ["Frozen encoder and settings derive from prior development on this dataset.",
                              "Selection and temperature fitting reuse this validation cohort. Intervals are conditional development diagnostics.",
                              "Grouping follows the prepared manifest. Source-specific patient identity and annotation review remain required.",
                              "Rare-class support and independent external evaluation remain prerequisites for promotion."]}
    (output / "development.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--bootstrap", type=int, default=200)
    parser.add_argument("--content-audit", type=Path, help="Require complete matching byte coverage and zero cross-split byte duplicates in this saved audit")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 64 or not 1 <= args.threads <= 4 or not 100 <= args.bootstrap <= 1000:
        parser.error("Use batch size 1–64, CPU threads 1–4 and bootstrap rounds 100–1000")
    result = run(args.model_id, args.output, batch_size=args.batch_size, threads=args.threads, rounds=args.bootstrap, content_audit=args.content_audit)
    print(json.dumps({"status": result["status"], "validation_macro_f1_difference": result["validation_macro_f1_difference"]}))


if __name__ == "__main__":
    main()
