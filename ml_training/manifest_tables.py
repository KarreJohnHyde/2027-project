"""Stable CSV views of canonical manifests. Empty experiment tables never invent runs or metrics."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

TABLES = {
    "dataset_inventory": ["dataset_id", "dataset_version", "manifest_canonical_sha256", "authorization_status", "cases"],
    "file_integrity": ["case_id", "role", "relative_path", "sha256"],
    "case_manifest": ["case_id", "patient_id", "image_sha256", "mask_sha256", "split"],
    "label_mapping": ["label_id", "label_name", "mapping_status"],
    "split_manifest": ["patient_id", "split", "manifest_canonical_sha256"],
    "preprocessing_manifest": ["case_id", "preprocessing_version", "status", "output_sha256"],
    "training_runs": ["run_id", "dataset_version", "seed", "checkpoint_sha256", "status"],
    "model_evaluation": ["run_id", "patient_id", "label_id", "metric", "value", "unit", "eligibility_status"],
    "asset_inventory": ["asset_id", "source_sha256", "derivative_sha256", "coordinate_frame", "rights_status"],
    "provenance_links": ["case_id", "source_sha256", "manifest_canonical_sha256", "transform_status"],
}


def export_tables(manifest: dict, directory: Path, *, public=False, execution: dict | None = None, manifest_file_sha256: str | None = None) -> dict:
    if directory.exists(): raise ValueError("NEW_MANIFEST_TABLE_DIRECTORY_REQUIRED")
    if manifest.get("kind") != "volumetric_segmentation_manifest": raise ValueError("VOLUMETRIC_MANIFEST_REQUIRED")
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    def identifier(value): return "group-"+hashlib.sha256(str(value).encode()).hexdigest()[:24] if public else str(value)
    rows = {name: [] for name in TABLES}
    rows["dataset_inventory"].append({"dataset_id": manifest["dataset_id"], "dataset_version": manifest["dataset_version"],
        "manifest_canonical_sha256": digest, "authorization_status": manifest["provenance"]["license_gate"]["authorization_status"], "cases": len(manifest["cases"])})
    assignments = {}
    for case in manifest["cases"]:
        case_id, patient_id = identifier(case["case_id"]), identifier(case["patient_id"])
        split = case["split"]
        if split not in {"train", "val", "test"} or patient_id in assignments and assignments[patient_id] != split:
            raise ValueError("PATIENT_SPLIT_LEAKAGE")
        assignments[patient_id] = split
        rows["case_manifest"].append({"case_id": case_id, "patient_id": patient_id, "image_sha256": case["image_sha256"], "mask_sha256": case["mask_sha256"], "split": split})
        for role in ("image", "mask"):
            rows["file_integrity"].append({"case_id": case_id, "role": role, "relative_path": "" if public else case[f"{role}_path"], "sha256": case[f"{role}_sha256"]})
            rows["provenance_links"].append({"case_id": case_id, "source_sha256": case[f"{role}_sha256"], "manifest_canonical_sha256": digest, "transform_status": "ORIGINAL_INPUT_UNMODIFIED"})
        rows["preprocessing_manifest"].append({"case_id": case_id, "preprocessing_version": (manifest.get("task_profile") or {}).get("baseline", {}).get("preprocessing", "UNSPECIFIED"), "status": "NOT_RECORDED", "output_sha256": None})
    rows["split_manifest"] = [{"patient_id": patient, "split": split, "manifest_canonical_sha256": digest} for patient, split in sorted(assignments.items())]
    rows["label_mapping"] = [{"label_id": label["id"], "label_name": label["name"], "mapping_status": "SOURCE_LABEL_ONLY_ATLAS_UNVERIFIED"} for label in manifest["labels"]]
    execution_digest = None
    if execution is not None:
        if (not manifest_file_sha256 or execution.get("manifest_sha256") != manifest_file_sha256
                or execution.get("dataset_version") != manifest["dataset_version"]):
            raise ValueError("EXECUTION_MANIFEST_BINDING_MISMATCH")
        execution_digest = hashlib.sha256(json.dumps(execution, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        run_id = execution.get("run_id")
        if not isinstance(run_id, str) or not run_id: raise ValueError("EXECUTION_RUN_ID_REQUIRED")
        config = execution.get("config") or {}
        rows["training_runs"].append({"run_id": identifier(run_id), "dataset_version": manifest["dataset_version"],
            "seed": config.get("seed"), "checkpoint_sha256": (execution.get("checkpoint") or {}).get("sha256"), "status": execution.get("execution_status")})
        for row in rows["preprocessing_manifest"]:
            row.update(preprocessing_version=config.get("preprocessing_version", row["preprocessing_version"]), status="RUN_PIPELINE_DECLARED")
        case_index = {case["case_id"]: case for case in manifest["cases"]}
        labels = {str(label["id"]) for label in manifest["labels"]}
        seen = set()
        for measured in (execution.get("held_out_test") or {}).get("cases", []):
            case = case_index.get(measured.get("case_id"))
            if not case or case["split"] != "test" or measured.get("patient_id") != case["patient_id"] or case["case_id"] in seen:
                raise ValueError("EVALUATION_CASE_BINDING_MISMATCH")
            seen.add(case["case_id"])
            for label, scores in measured.get("classes", {}).items():
                if str(label) not in labels: raise ValueError("EVALUATION_LABEL_BINDING_MISMATCH")
                for metric, unit in (("dice", "ratio"), ("iou", "ratio"), ("hd95_mm", "mm"), ("average_surface_distance_mm", "mm")):
                    if metric not in scores: continue
                    value = scores[metric]
                    if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                        raise ValueError("INVALID_RECORDED_METRIC")
                    rows["model_evaluation"].append({"run_id": identifier(run_id), "patient_id": identifier(case["patient_id"]), "label_id": label,
                        "metric": metric, "value": value, "unit": unit,
                        "eligibility_status": "UNDEFINED" if value is None else "SYNTHETIC_TEST_ONLY" if execution.get("synthetic_test_fixture") else "RECORDED_NOT_INDEPENDENTLY_VALIDATED"})
    directory.mkdir(parents=True)
    files = {}
    def safe(value):
        if value is None: return ""
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@")): return "'"+value
        return value
    for name, fields in TABLES.items():
        path = directory / f"{name}.csv"
        with path.open("x", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader()
            writer.writerows({k: safe(v) for k, v in row.items()} for row in rows[name])
        files[path.name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "rows": len(rows[name])}
    result = {"schema_version": "medtwin.manifest-tables.v1", "source_manifest_canonical_sha256": digest, "public_minimized": public,
              "execution_record_canonical_sha256": execution_digest, "execution_binding": "MATCHED_DATASET_AND_MANIFEST_FILE_HASH" if execution is not None else "NO_EXECUTION_RECORD_SUPPLIED",
              "null_semantics": "Empty CSV cell means unavailable or not computed; never zero.", "string_escaping": "Spreadsheet formula prefixes escaped with an apostrophe.",
              "clinical_validation": False, "files": files,
              "notice": "Run/metric rows require a supplied matching execution record. Pipeline declarations are not serialized preprocessing-output hashes. Checkpoint integrity and scientific validity are not independently verified by this CSV projection. Public mode omits paths and pseudonymizes identifiers; privacy review is still required."}
    (directory / "tables.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True); parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--execution", type=Path, help="Optional execution.json bound to this exact manifest file and dataset version")
    args = parser.parse_args()
    manifest_bytes = args.manifest.read_bytes()
    result = export_tables(json.loads(manifest_bytes.decode("utf-8")), args.output, public=args.public,
        execution=json.loads(args.execution.read_text(encoding="utf-8")) if args.execution else None,
        manifest_file_sha256=hashlib.sha256(manifest_bytes).hexdigest())
    print(json.dumps({"tables": len(result["files"]), "public_minimized": result["public_minimized"]}))
