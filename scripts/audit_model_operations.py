"""Read-only catalogue/gate audit and optional real upload-network checkpoint loading.

Checkpoint loading is a software check, not an applicable-input prediction or
clinical validation. Unsupported/failed/proposed entries remain explicit blockers.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def audit(load_checkpoints=False):
    from app.services import model_registry, model_inference
    rows = []
    for model in model_registry.list_models()["models"]:
        identifier = model["model_id"]
        row = {"model_id": identifier, "registry_state": model["registry_state"], "clinical_activation": False,
               "checkpoint_hash_matches": model["activation"]["checkpoint_hash_matches"],
               "execution": "NOT_EXECUTED", "inference_accuracy_verified": False}
        if model.get("research_inference"):
            gate = model_inference.research_gate(model)
            row["research_gate"] = gate
            if not gate["allowed"]: row["execution"] = "BLOCKED_BY_DECLARED_GATES"
            elif load_checkpoints and model.get("inference_input", "image_2d") in model_inference.UPLOAD_INPUTS:
                started = time.perf_counter()
                try:
                    network, payload, device = model_inference.load_model(model)
                    if not payload.get("kind"): raise ValueError("CHECKPOINT_KIND_MISSING")
                    row.update(execution="CHECKPOINT_LOAD_SUCCEEDED", device=str(device), milliseconds=(time.perf_counter()-started)*1000)
                    # The serving cache owns at most one network; this audit does
                    # not retain a second reference when the next is constructed.
                    del network, payload, device
                except Exception as exc:
                    row.update(execution="CHECKPOINT_LOAD_FAILED", error_type=type(exc).__name__)
            else: row["execution"] = "GATE_ALLOWED_REQUIRES_TASK_SPECIFIC_EXECUTION"
        elif identifier == "medcat_adapter" and model["registry_state"] == "CHECKPOINT_MISSING":
            row["execution"] = "GENERAL_CLINICAL_MODEL_PACK_REQUIRED"
        elif model.get("processor_only") or identifier in {"scispacy_adapter", "medspacy_context_adapter", "radgraph_adapter"}:
            row["execution"] = "PROCESSOR_REQUIRES_OWN_WORKFLOW_TEST"
        elif model.get("inference_route"):
            row["execution"] = "DEDICATED_ROUTE_REQUIRES_OWN_WORKFLOW_TEST"
        else: row["execution"] = "NO_MODEL_EXECUTION_ROUTE"
        rows.append(row)
        print(json.dumps({"model_id": identifier, "execution": row["execution"]}), flush=True)
    failed = [r["model_id"] for r in rows if r["execution"] in {"BLOCKED_BY_DECLARED_GATES", "CHECKPOINT_LOAD_FAILED", "NO_MODEL_EXECUTION_ROUTE", "GENERAL_CLINICAL_MODEL_PACK_REQUIRED"}]
    return {"schema_version": "medtwin.model-operations-audit.v1", "models": rows, "catalogue_count": len(rows),
            "checkpoint_load_succeeded": sum(r["execution"] == "CHECKPOINT_LOAD_SUCCEEDED" for r in rows),
            "blocked_or_failed_entries": failed, "all_declared_models_working": False,
            "clinical_validation": False, "registry_modified": False,
            "scope": "Actual checkpoint construction where the upload adapter supports it; other workflows and scientific validity require separate checks."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--load-checkpoints", action="store_true")
    args = parser.parse_args()
    if args.output.exists(): parser.error("Use a fresh output path")
    os.environ.setdefault("HF_HUB_OFFLINE", "1"); os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    result = audit(args.load_checkpoints)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2); handle.write("\n")
    return 1 if result["blocked_or_failed_entries"] else 0


if __name__ == "__main__": raise SystemExit(main())
