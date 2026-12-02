"""Seal CPU replacement recipes and inspect existing rights. Never starts training."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]


def prepare():
    from app.services.resource_rights import gate_file
    from ml_training.mitbih import ARCHIVE, DS1, DS2
    from ml_training.replacement_cpu import independent_records
    registry = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))
    models = {m["model_id"]: m for m in registry["models"]}
    recipes = []
    for identity, dataset, path in [
        ("heart_failure_survival_cox", "uci-heart-failure-clinical-records", ROOT / "heart_failure_clinical_records_dataset.csv"),
        ("ecg_mitbih_beat_classifier", "mitbih-arrhythmia-1.0.0", ARCHIVE),
    ]:
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if digest != models[identity]["artifact_bundle"]["dataset_version"]:
            raise ValueError("SOURCE_COHORT_HASH_CHANGED")
        requirements = [{"resource_id": f"{dataset}:{kind}", "sha256": digest} for kind in ["dataset", "annotations"]]
        rights = gate_file(ROOT / "rights_registry/resources.json", requirements, "training", ROOT, required_types=("dataset", "annotations"))
        recipes.append({"candidate_id": identity + "_cpu_r2", "original_model_id": identity,
                        "source_sha256": digest, "rights_requirements": requirements, "training_rights_gate": rights,
                        "status": "PREPARED_NOT_EXECUTED" if rights["allowed"] else "BLOCKED_PENDING_TRAINING_RIGHTS_REVIEW",
                        "registry_promotion": False, "independent_evaluation_required": True})
    development, test, excluded = independent_records(DS1, DS2)
    return {"schema_version": "medtwin.cpu-replacement-preparation.v1", "device": "cpu", "maximum_threads": 2,
            "rights_inventory_sha256": hashlib.sha256((ROOT / "rights_registry/resources.json").read_bytes()).hexdigest(),
            "gpu_training_authorized": False, "training_executed": False, "original_artifacts_modified": False,
            "candidates": recipes, "heart_selection": "Five development folds, fold-local scaling, integrated Brier loss; fixed ridge and feature-subset candidates.",
            "beat_selection": "Balanced CPU gradient boosting over normalized morphology and reference RR features; minimum validation class recall then macro F1.",
            "beat_records": {"development": development, "test": test, "excluded_shared_patient_development": excluded},
            "patient_linkage_source": "https://physionet.org/content/mitdb/1.0.0/",
            "recipe_sha256": hashlib.sha256((ROOT / "ml_training/replacement_cpu.py").read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = prepare()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(receipt, handle, indent=2)
        handle.write("\n")
    print(json.dumps({"training_executed": False, "candidates": [{"id": r["candidate_id"], "state": r["status"]} for r in receipt["candidates"]]}))


if __name__ == "__main__":
    main()
