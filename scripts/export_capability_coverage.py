"""Export declared organ/test/target/checkpoint coverage with current artifact gates.

No model is activated and class names are never promoted to clinical diagnoses.
"""
from __future__ import annotations

import csv
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def build_rows(models):
    rows = []
    for model in models:
        bundle = model["artifact_bundle"]
        if model.get("processor_only") or not bundle.get("checkpoint_path"):
            continue
        segmentation = "segmentation" in model["task"]
        for label in model.get("supported_classes", []):
            if label == "background":
                continue
            rows.append({"organ_or_system": label if segmentation and model["anatomy"] == "multi_system" else model["anatomy"],
                         "test_type": ";".join(model.get("supported_modalities", [])),
                         "target": label, "target_kind": "ANATOMICAL_OR_LESION_MASK" if segmentation else "DECLARED_LABEL",
                         "task": model["task"], "model_id": model["model_id"],
                         "checkpoint_sha256": bundle.get("checkpoint_sha256"),
                         "preprocessing_version": bundle.get("preprocessing_version"),
                         "dataset_version": bundle.get("dataset_version"),
                         "dataset_licence": bundle.get("dataset_license"),
                         "research_artifact_gate_passed": bool(model.get("research_gate", {}).get("allowed")),
                         "research_input": model.get("inference_input") or "dedicated_adapter_or_not_registered",
                         "dedicated_endpoint": model.get("inference_route"),
                         "registry_activation_gate_passed": model["activation"]["eligible"],
                         "registry_validated_flag": model.get("validated", False),
                         "evaluation_report": bundle.get("evaluation_report_path"),
                         "limitations": " ".join(model.get("limitations", []))})
    return rows


# Owner's organ-level functionality checklist. Every profile receives a disposition for each item.
CAPABILITIES = (
    "medical_input_validation", "organ_identification", "image_quality_analysis", "disease_classification",
    "object_detection", "segmentation", "roi_localization", "image_insights", "highlighted_areas",
    "key_findings", "anatomical_labels", "quantitative_measurements", "confidence_and_uncertainty",
    "explainability", "medical_report_integration", "medical_image_2d", "reference_anatomy_3d",
    "patient_specific_reconstruction", "spatial_registration", "anatomical_roi_mapping", "historical_comparison",
    "clinical_risk_forecasting", "quantitative_trajectory_forecasting", "future_medical_image_forecasting",
    "future_anatomy_3d_forecasting", "multimodal_predictive_analytics", "evidence_linked_reporting",
)
MODEL_TASKS = {
    "disease_classification": "classification",
    "object_detection": "detection",
    "segmentation": "segmentation",
}
FUTURE_OUTPUTS = {
    "clinical_risk_forecasting", "quantitative_trajectory_forecasting", "future_medical_image_forecasting",
    "future_anatomy_3d_forecasting", "multimodal_predictive_analytics",
}
SPATIAL_OUTPUTS = {"patient_specific_reconstruction", "spatial_registration", "anatomical_roi_mapping"}


def delivery_rows(matrix):
    for item in matrix["items"]:
        models = item["models"]
        assets = sorted({asset for reference in item["references"] for asset in reference["asset_ids"]})
        declared_tasks = sorted({task for model in models for task in model["matched_dataset_task_ids"]})
        for capability in CAPABILITIES:
            task = MODEL_TASKS.get(capability)
            matched = [m for m in models if task and task in m["task"].split("_")]
            if task:
                # A classification label alone cannot establish that the label is a disease endpoint.
                state = "MODEL_TARGET_LINK_REQUIRES_TASK_VALIDATION" if matched else "NO_MODEL_TARGET_LINK"
            elif capability in FUTURE_OUTPUTS:
                state = "REQUIRES_INDEPENDENT_ENDPOINT_AND_HORIZON_EVIDENCE"
            elif capability in SPATIAL_OUTPUTS:
                state = "REQUIRES_VALIDATED_SOURCE_GEOMETRY_AND_APPLICABILITY"
            elif capability in {"anatomical_labels", "reference_anatomy_3d"}:
                state = ("LOCAL_REFERENCE_ASSET_LINKED" if assets else
                         "REFERENCE_TERM_LINKED" if item["references"] else "NO_EXACT_REFERENCE_LINK")
            else:
                state = "REQUIRES_SOURCE_AND_WORKFLOW_VERIFICATION"
            yield {
                "profile_id": item["id"],
                "profile": item["label"],
                "systems": ";".join(item["system_ids"]),
                "laterality": item["laterality"] or "",
                "modalities": ";".join(item["modalities"]),
                "capability": capability,
                "evidence_state": state,
                "model_ids": ";".join(m["model_id"] for m in matched),
                "model_labels": ";".join(f"{m['model_id']}:{target}" for m in matched for target in m["targets"]),
                "matched_dataset_task_ids": ";".join(declared_tasks),
                "local_reference_asset_ids": ";".join(assets),
                "forecast_profile_status": item["forecast"]["status"] if capability in FUTURE_OUTPUTS else "",
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--organ-profiles", type=Path, help="Export the complete organ and atlas coverage matrix to a new JSON file.")
    mode.add_argument("--delivery-matrix", type=Path, help="Export the 27 requirements for each organ profile to a new CSV file.")
    args = parser.parse_args()
    if args.delivery_matrix is not None:
        from app.services.organ_coverage import coverage

        result = coverage()
        rows = list(delivery_rows(result))
        if not rows:
            raise SystemExit("No organ profiles were available to export")
        args.delivery_matrix.parent.mkdir(parents=True, exist_ok=True)
        with args.delivery_matrix.open("x", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(json.dumps({"profiles": result["summary"]["structures"], "capabilities": len(CAPABILITIES), "rows": len(rows)}))
        return
    if args.organ_profiles is not None:
        from app.services.organ_coverage import coverage
        result = coverage()
        args.organ_profiles.parent.mkdir(parents=True, exist_ok=True)
        with args.organ_profiles.open("x", encoding="utf-8") as output:
            json.dump(result, output, indent=2, allow_nan=False)
        print(json.dumps(result["summary"]))
        return
    from app.services.model_registry import list_models
    from datetime import datetime, timezone

    models = list_models()["models"]
    rows = build_rows(models)
    source = ROOT / "model_registry/models.json"
    summary = {"registry_entries": len(models), "checkpoint_backed_entries": len({row["model_id"] for row in rows}),
               "declared_target_rows": len(rows),
               "generic_research_artifact_gates_passed": sum(bool(m.get("research_gate", {}).get("allowed")) for m in models),
               "registry_activation_gates_passed": sum(m["activation"]["eligible"] for m in models)}
    result = {"schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
              "generator": "scripts/export_capability_coverage.py", "registry_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "summary": summary,
              "scope": "Declared targets with checkpoints and recomputed registry gates; not verified clinical capabilities.",
              "limitations": ["A segmentation label establishes anatomy/lesion scope, not all-organ disease detection.",
                              "Registry activation eligibility is not regulatory approval or independent clinical validation.",
                              "Research artifact gates include evaluation-only survival baselines without upload serving.",
                              "Dedicated third-party adapters have additional source and input requirements.",
                              "A local evaluation can cover fewer structures than a model's declared label list."],
              "capabilities": rows}
    output = ROOT / "dataset_registry/capability_coverage.json"
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    target = ROOT / "docs/data/CAPABILITY_COVERAGE.csv"
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
