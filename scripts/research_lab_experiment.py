"""Plan or supervise a frozen development-only volumetric experiment.

Execution requires explicit local rights and GPU authorization. Commands are built
from a bounded recipe, never from shell text. The trainer never evaluates test
labels or publishes its candidate in this mode. Receipts preserve failed attempts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
TRAINER = ROOT / "ml_training/volumetric_multichannel.py"
sys.path.insert(0, str(ROOT))


def sha(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("REGULAR_ARTIFACT_REQUIRED")
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_json(path):
    if path.stat().st_size > 512*1024 or path.is_symlink():
        raise ValueError("BOUNDED_PROTOCOL_REQUIRED")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def plan(record, manifest, split_manifest, preprocessing, recipe, output):
    if record.get("kind") != "experiment_protocol" or record.get("freshness") != "CURRENT" or (record.get("review") or {}).get("decision") != "APPROVED":
        raise ValueError("APPROVED_CURRENT_EXPERIMENT_PROTOCOL_REQUIRED")
    p = record["payload"]
    if any(sha(path) != p[field] for path, field in [(manifest, "dataset_manifest_sha256"), (split_manifest, "split_manifest_sha256"),
            (preprocessing, "preprocessing_sha256"), (TRAINER, "code_sha256")]):
        raise ValueError("FROZEN_LOCAL_ARTIFACT_HASH_MISMATCH")
    recipe_hash = hashlib.sha256(json.dumps(recipe, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    if recipe_hash != p["recipe_sha256"]:
        raise ValueError("FROZEN_RECIPE_HASH_MISMATCH")
    cases = read_json(manifest).get("cases", [])
    declared_splits = read_json(split_manifest)
    actual_splits = {row["case_id"]: {"patient_id": row["patient_id"], "split": row["split"]} for row in cases}
    if not actual_splits or len(actual_splits) != len(cases) or actual_splits != declared_splits:
        raise ValueError("SPLIT_FILE_DOES_NOT_MATCH_DATASET_MANIFEST")
    patient_splits = {}
    for item in actual_splits.values():
        if item["split"] not in {"train", "val", "test"} or patient_splits.setdefault(item["patient_id"], item["split"]) != item["split"]:
            raise ValueError("SUBJECT_SPLIT_LEAKAGE")
    if set(patient_splits.values()) != {"train", "val", "test"}:
        raise ValueError("TRAIN_VALIDATION_TEST_PARTITIONS_REQUIRED")
    allowed = {"epochs", "iterations_per_epoch", "init_filters", "batch_size", "learning_rate", "foreground_probability", "validate_every", "channel_names", "class_weights", "patch_size", "intensity", "selection"}
    if set(recipe) - allowed:
        raise ValueError("UNSUPPORTED_EXPERIMENT_RECIPE_FIELD")
    for key, low, high in [("epochs", 1, 1000), ("iterations_per_epoch", 1, 10000), ("init_filters", 4, 64), ("batch_size", 1, 16), ("validate_every", 1, 1000)]:
        if type(recipe.get(key)) is not int or not low <= recipe[key] <= high:
            raise ValueError("BOUNDED_INTEGER_RECIPE_REQUIRED")
    for key, low, high in [("learning_rate", 1e-7, .1), ("foreground_probability", 0., 1.)]:
        val = recipe.get(key)
        if type(val) not in {int, float} or not math.isfinite(val) or not low <= val <= high:
            raise ValueError("FINITE_RECIPE_VALUE_REQUIRED")
    if recipe.get("intensity") not in {"ct", "mr"} or recipe.get("selection") not in {"minimum_structure", "macro"}:
        raise ValueError("EXPLICIT_INTENSITY_AND_SELECTION_REQUIRED")
    if p["selection_metric"] == "tumour_dice" and recipe["selection"] != "minimum_structure":
        raise ValueError("TUMOUR_EXPERIMENT_REQUIRES_CLASS_AWARE_SELECTION")
    channels = recipe.get("channel_names", [])
    if not isinstance(channels, list) or not 1 <= len(channels) <= 8 or any(not isinstance(c, str) or not c.isidentifier() or len(c) > 32 for c in channels):
        raise ValueError("BOUNDED_CHANNEL_NAMES_REQUIRED")
    patch = recipe.get("patch_size", [])
    weights = recipe.get("class_weights", [])
    if not isinstance(patch, list) or len(patch) != 3 or any(type(x) is not int or not 8 <= x <= 256 for x in patch):
        raise ValueError("BOUNDED_PATCH_REQUIRED")
    if not isinstance(weights, list) or not 2 <= len(weights) <= 20 or any(type(x) not in {int, float} or not math.isfinite(x) or not 0 < x <= 100 for x in weights):
        raise ValueError("BOUNDED_CLASS_WEIGHTS_REQUIRED")
    if output.exists():
        raise ValueError("NEW_EXPERIMENT_OUTPUT_REQUIRED")
    command = [sys.executable, "-m", "ml_training.volumetric_multichannel", "train", "--development-only", "--manifest", str(manifest.resolve()),
               "--output-dir", str(output.resolve() / "candidate"), "--model-id", p["model_id"], "--seed", str(p["seed"]), "--workers", "0"]
    for key, value in recipe.items():
        command.append("--"+key.replace("_", "-"))
        command.extend([str(v) for v in value] if isinstance(value, list) else [str(value)])
    return {"schema_version": "medtwin.supervised-experiment.v1", "protocol_id": record["id"], "protocol_digest": record["digest"],
            "model_id": p["model_id"], "preprocessing_path": str(preprocessing.resolve()), "split_manifest_path": str(split_manifest.resolve()),
            "labels": read_json(manifest).get("labels", {}),
            "command": command, "dataset_manifest_sha256": p["dataset_manifest_sha256"], "split_manifest_sha256": p["split_manifest_sha256"],
            "preprocessing_sha256": p["preprocessing_sha256"], "code_sha256": p["code_sha256"], "recipe_sha256": recipe_hash,
            "maximum_wall_seconds": p["maximum_gpu_hours"]*3600, "maximum_process_tree_rss_bytes": p["maximum_memory_gb"]*1024**3,
            "resource_semantics": "Wall-clock upper bound and observed process-tree RSS. Actual GPU utilization and VRAM are not metered.",
            "test_evaluated": False, "registry_promotion": False}


def seal_development_candidate(prepared, output):
    from ml_training.candidate_bundle import seal
    inputs = output / "seal-inputs"
    inputs.mkdir(exist_ok=False)
    content = {"labels": prepared["labels"], "thresholds": {"status": "NOT_FITTED_DEVELOPMENT_CANDIDATE"},
               "calibration": {"status": "NOT_FITTED_DEVELOPMENT_CANDIDATE"},
               "model_card": {"model_id": prepared["model_id"], "scope": "Development candidate; validation selection only.",
                              "test_evaluated": False, "clinical_activation": False, "independent_evaluation_required": True}}
    for name, value in content.items():
        with (inputs / f"{name}.json").open("x", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2)
    preprocessing, splits = Path(prepared["preprocessing_path"]), Path(prepared["split_manifest_path"])
    if sha(preprocessing) != prepared["preprocessing_sha256"] or sha(splits) != prepared["split_manifest_sha256"]:
        raise ValueError("SEAL_INPUT_CHANGED_DURING_TRAINING")
    sources = {"weights": str(output / "candidate/best.pt"), "evaluation": str(output / "candidate/execution.json"),
               "preprocessing": str(preprocessing), "split_manifest": str(splits),
               **{key: str(inputs/f"{key}.json") for key in content}}
    return seal(sources, output/"sealed-candidate", model_id=prepared["model_id"], version=f"development-{prepared['recipe_sha256'][:12]}")


def stop_tree(process):
    try:
        parent = psutil.Process(process.pid)
        targets = [*parent.children(recursive=True), parent]
        for child in targets:
            try:
                child.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(targets, timeout=3)
        for child in alive:
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
    except psutil.NoSuchProcess:
        pass


def execute(prepared, output):
    from ml_training.authorization import require_training_authorization
    require_training_authorization(prepared.get("model_id","")," ".join(prepared.get("command",[])))
    output.mkdir(parents=True, exist_ok=False)
    result = {**prepared, "state": "failed", "failure_reason": "PROCESS_NOT_STARTED"}
    start = time.monotonic(); peak = 0; process = None
    try:
        with (output / "execution.log").open("x", encoding="utf-8") as log:
            process = subprocess.Popen(prepared["command"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}, shell=False)
            parent = psutil.Process(process.pid)
            reason = None
            while process.poll() is None:
                try:
                    rss = sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)] if p.is_running())
                except psutil.NoSuchProcess:
                    rss = peak
                peak = max(peak, rss)
                if time.monotonic()-start > prepared["maximum_wall_seconds"]:
                    reason = "WALL_TIME_BUDGET_EXCEEDED"
                elif rss > prepared["maximum_process_tree_rss_bytes"]:
                    reason = "PROCESS_MEMORY_BUDGET_EXCEEDED"
                if reason:
                    stop_tree(process)
                    break
                time.sleep(.2)
            exit_code = process.wait()
            result.update(state="completed" if exit_code == 0 and reason is None else "failed",
                          failure_reason=reason or ("TRAINER_EXIT_NONZERO" if exit_code else None), exit_code=exit_code)
    except (OSError, psutil.Error):
        result.update(state="failed", failure_reason="SUPERVISOR_OR_PROCESS_ERROR")
    finally:
        if process and process.poll() is None:
            stop_tree(process)
        result.update(wall_hours=(time.monotonic()-start)/3600, observed_process_tree_peak_gb=peak/1024**3,
                      code_unchanged=sha(TRAINER) == prepared["code_sha256"])
        if not result["code_unchanged"]:
            result.update(state="failed", failure_reason="TRAINER_CHANGED_DURING_EXECUTION")
        if result["state"] == "completed":
            try:
                result["candidate_bundle"] = seal_development_candidate(prepared, output)
            except (OSError, ValueError, KeyError):
                result.update(state="failed", failure_reason="CANDIDATE_SEAL_FAILED_TRAINING_OUTPUT_RETAINED")
        with (output / "execution-receipt.json").open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True, help="Exported approved Research Lab experiment record")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--split-manifest", type=Path, required=True)
    parser.add_argument("--preprocessing", type=Path, required=True)
    parser.add_argument("--recipe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--rights-reviewed-and-training-authorized", action="store_true")
    args = parser.parse_args()
    try:
        prepared = plan(read_json(args.protocol), args.manifest, args.split_manifest, args.preprocessing, read_json(args.recipe), args.output)
        if args.execute:
            if not args.rights_reviewed_and_training_authorized:
                parser.error("Execution needs explicit rights review and training authorization")
            result = execute(prepared, args.output)
            print(json.dumps({"state": result["state"], "test_evaluated": False, "registry_promotion": False}))
            return 0 if result["state"] == "completed" else 2
        print(json.dumps(prepared, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(2, "Experiment refused: review the frozen input hashes, recipe bounds and protocol approval.\n")


if __name__ == "__main__":
    raise SystemExit(main())
