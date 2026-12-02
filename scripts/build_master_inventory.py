"""Read-only, byte-bound model inventory. Never loads weights or accesses patient records.

Writes a NEW evidence directory. Registry declarations and historical evaluation
metrics remain distinct from current execution, rights and independent validation.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def reference(value, root=ROOT):
    if not value:
        return {"path": None, "exists": False, "sha256": None}
    relative = Path(value)
    path = (root / relative).resolve()
    if relative.is_absolute() or not path.is_relative_to(root.resolve()):
        return {"path": "OUTSIDE_AUDIT_SCOPE", "exists": False, "sha256": None}
    return {"path": relative.as_posix(), "exists": path.is_file(),
            "sha256": digest(path) if path.is_file() else None}


def model_row(model, root=ROOT):
    bundle = model["artifact_bundle"]
    checkpoint = reference(bundle.get("checkpoint_path") or model.get("weights_path"), root)
    checkpoint["declared_sha256"] = bundle.get("checkpoint_sha256")
    checkpoint["matches_declared"] = bool(checkpoint["sha256"] and checkpoint["sha256"] == checkpoint["declared_sha256"])
    report = reference(bundle.get("evaluation_report_path"), root)
    measured = {}
    if report["exists"] and report["path"].endswith(".json"):
        # Only explicitly selected aggregate fields; never copy predictions,
        # source rows, worst-case records or patient identifiers into the audit.
        raw = json.loads((root / report["path"]).read_text(encoding="utf-8"))
        measured = {key: raw[key] for key in ("task_id", "dataset_id", "dataset_version", "split_method", "split_counts",
                    "test_n", "metrics", "confidence_intervals_95", "limitations") if key in raw}
    state = ("UNSUPPORTED" if model["status"] == "UNSUPPORTED" else
             "NOT_CONFIGURED" if model["status"] in {"WEIGHTS_MISSING", "NOT_INSTALLED", "DEPENDENCY_MISSING"} else
             "UNVALIDATED" if model["status"] == "FAILED" or (model.get("research_quality_assessment") or {}).get("status") == "FAILED_DECLARED_TARGET" or
                 (model.get("validation_readiness") or {}).get("run_scope") == "EXPLORATORY_ONLY" else
             "INCOMPLETE" if not model.get("processor_only") and bundle.get("checkpoint_path") and not checkpoint["matches_declared"] else
             "RESEARCH_ONLY")
    return {"model_id": model["model_id"], "display_name": model["display_name"], "state": state,
            "registry_status": model["status"], "processor_only": model.get("processor_only", False),
            "organ": model.get("anatomy"), "task": model["task"], "label_ontology": model.get("supported_classes", []),
            "framework": model.get("framework"), "adapter": model.get("adapter"),
            "modalities": model.get("supported_modalities", []), "supported_inputs": model.get("supported_inputs", []),
            "input_contract": model.get("inference_input"), "input_envelope": bundle.get("input_envelope"),
            "checkpoint": checkpoint, "evaluation_report": report, "historical_evaluation": measured,
            "dataset_version_declared": bundle.get("dataset_version"), "dataset_licence_declared": bundle.get("dataset_license"),
            "split_manifest": reference(bundle.get("split_manifest_path"), root),
            "quality_assessment": model.get("research_quality_assessment"), "limitations": model.get("limitations", []),
            "validation_readiness": model.get("validation_readiness"),
            "rights_resources_declared": model.get("rights_resources", []),
            "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT", "clinical_activation": False,
            "public_commercial_eligibility": "NOT_ESTABLISHED",
            "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT", "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT / "artifacts"):
        parser.error("Use a NEW directory under artifacts; existing evidence is preserved")
    registry_path = ROOT / "model_registry/models.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    identifiers = [model["model_id"] for model in registry["models"]]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("DUPLICATE_MODEL_ID")
    rows = [model_row(model) for model in registry["models"]]
    rights_path = ROOT / "rights_registry/resources.json"
    rights = json.loads(rights_path.read_text(encoding="utf-8"))["resources"]
    versions = {}
    for name in ("torch", "numpy", "SQLAlchemy", "fastapi", "pytest"):
        try: versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError: versions[name] = "NOT_INSTALLED"
    payload = {"schema_version": "medtwin.master-capability-matrix.v1", "recorded_at": datetime.now(timezone.utc).isoformat(),
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "working_tree_clean": False, "registry_sha256": digest(registry_path), "versions": versions,
        "scope": "Read-only inventory and historical aggregate metrics. No weights loaded, inference run, rights approved or medical validation inferred.",
        "model_count": len(rows), "matching_checkpoint_count": sum(row["checkpoint"]["matches_declared"] for row in rows),
        "state_counts": dict(Counter(row["state"] for row in rows)), "clinical_activation_count": 0,
        "rights_inventory": {"path": "rights_registry/resources.json", "sha256": digest(rights_path), "count": len(rights),
            "approval_counts": dict(Counter(row["approval_status"] for row in rights)),
            "notice": "Existing declarations are inventory, not new exact-purpose permission. Training and deployment approvals remain separate."},
        "models": rows,
        "capabilities": [
            {"id": "patient_atlas_registration", "state": "UNVALIDATED", "blocker": "REAL_INDEPENDENT_REGISTRATION_EVIDENCE_UNAVAILABLE"},
            {"id": "future_anatomy", "state": "UNVALIDATED", "blocker": "PREDICTIVE_ANATOMY_UNVALIDATED"},
            {"id": "learned_longitudinal_forecasting", "state": "NOT_CONFIGURED", "blocker": "LONGITUDINAL_DATASET_UNAVAILABLE"},
            {"id": "medcat_concept_linking", "state": "NOT_CONFIGURED", "blocker": "MEDCAT_MODEL_PACK_UNAVAILABLE"},
            {"id": "kidney_replacement_training", "state": "RIGHTS_BLOCKED", "blocker": "BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW"}],
        "training_runs_started": 0, "patient_records_accessed": False, "programme_complete": False}
    output.mkdir(parents=True, exist_ok=False)
    (output / "capability_matrix.json").write_text(json.dumps(payload, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    cards = output / "cards"; cards.mkdir()
    index = ["# Model card index", "", "Generated from exact local registry/checkpoint/report bytes. Historical metrics are not fresh inference or independent validation. All models remain outside clinical activation. Exact-purpose rights and commercial/public eligibility remain unverified by this audit.", "", "| Model | Task / organ | State | Checkpoint byte match |", "| --- | --- | --- | --- |"]
    for row in rows:
        identifier = row["model_id"]
        index.append(f"| [{identifier}](cards/{identifier}.md) | {row['task']} / {row['organ']} | {row['state']} | {row['checkpoint']['matches_declared']} |")
        (cards / (identifier+".md")).write_text("# "+row["display_name"]+"\n\nMachine-readable passport (aggregate evidence only):\n\n```json\n"+json.dumps(row,indent=2,allow_nan=False)+"\n```\n",encoding="utf-8")
    (output / "MODEL_CARD_INDEX.md").write_text("\n".join(index)+"\n",encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("model_count", "matching_checkpoint_count", "state_counts", "clinical_activation_count")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
