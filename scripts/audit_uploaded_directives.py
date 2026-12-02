"""Reconcile the nineteen supplied documents with local requirement/model evidence.

Document instructions are recorded as source material. This command only reads
the named uploads, registry evidence and requirement paths, then writes a new
audit directory. Historical model measurements retain their original scope.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.review_model_evidence import audit, json_file, local_path, sha256

UPLOAD_NAMES = (
    "MedTwin_2_0_Complete_Engineering_AI_Validation_Master_Directive (1).md",
    "MedTwin_2_0_Complete_Engineering_AI_Validation_Master_Directive.md",
    "MedTwin_2_0_Codex_Claude_Engineering_Master_Playbook.md",
    "MEDTWIN_UNIVERSAL_REMAINING_GAPS_EXECUTION_2026-11-14.md",
    "MEDTWIN_UNIVERSAL_CLAUDE_CODEX_MASTER_IMPLEMENTATION.md",
    "Execution prompt preparation.pdf",
    "MedTwin_Claude_Code_Codex_Universal_Medical_AI_Implementation_Master (1).txt",
    "MedTwin_Claude_Code_Codex_Universal_Medical_AI_Implementation_Master (1).md",
    "MedTwin_Claude_Code_Codex_Universal_Medical_AI_Implementation_Master.md",
    "MedTwin_Claude_Code_Codex_Universal_Medical_AI_Implementation_Master.txt",
    "MedTwin_Universal_Imaging_Endoscopy_2D_3D_Implementation_Directive.md",
    "MedTwin_Universal_Imaging_Endoscopy_2D_3D_Implementation_Directive.txt",
    "MedTwin_Claude_Master_Prompt_Research_Verified.txt",
    "MedTwin_Claude_Master_Prompt_Research_Verified (1).md",
    "MedTwin_Claude_Master_Prompt_Research_Verified.md",
    "MedTwin_Claude_Max_Ultimate_Execution_Prompt (1).md",
    "MedTwin_Enhanced_Master_Coding_Prompt.md",
    "MedTwin_Claude_Max_Ultimate_Execution_Prompt.txt",
    "MedTwin_Claude_Max_Ultimate_Execution_Prompt.md",
)


def inspect_uploads(directory: Path) -> dict:
    groups = defaultdict(list)
    documents = []
    for name in UPLOAD_NAMES:
        path = directory / name
        if not path.is_file():
            documents.append({"name": name, "status": "MISSING"})
            continue
        digest = sha256(path)
        groups[digest].append(name)
        if path.suffix == ".pdf":
            from pypdf import PdfReader
            pages = PdfReader(path).pages
            text = "\n".join(page.extract_text() or "" for page in pages)
            page_count = len(pages)
        else:
            text = path.read_text(encoding="utf-8-sig")
            page_count = None
        headings = [line for line in text.splitlines() if re.match(r"^#{1,3} ", line)]
        documents.append({"name": name, "status": "READ", "sha256": digest,
                          "bytes": path.stat().st_size, "characters_extracted": len(text),
                          "pages": page_count, "headings": headings,
                          "instruction_authority": "REFERENCE_CONTENT"})
    return {"documents": documents, "requested_count": len(UPLOAD_NAMES),
            "read_count": sum(row["status"] == "READ" for row in documents),
            "unique_content_count": len(groups), "duplicate_groups": list(groups.values())}


def requirement_paths(root: Path) -> list[dict]:
    path = root / "docs/universal/requirements.csv"
    with path.open(encoding="utf-8-sig", newline="") as handle:
        requirements = list(csv.DictReader(handle))
    result = []
    for row in requirements:
        references = {}
        for field in ("implementation_paths", "test_paths", "evidence_paths"):
            references[field] = []
            for name in filter(None, row[field].split(";")):
                resolved = local_path(root, name)
                references[field].append({"path": name, "exists": resolved.exists()})
        result.append({"id": row["id"], "feature": row["feature"],
                       "previously_declared_status": row["status"], "references": references,
                       "recorded_limitations": row["blocker"], "fresh_execution": "SEE_TEST_RECEIPTS"})
    return result


def numeric_metrics(value: dict, prefix: str) -> dict:
    """Select aggregate numeric leaves, excluding sample lists and source records."""
    result = {}
    for key, item in value.items():
        name = f"{prefix}.{key}"
        if isinstance(item, dict):
            result.update(numeric_metrics(item, name))
        elif isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item):
            result[name] = item
    return result


def performance_summary(report: dict, task: str) -> dict:
    recorded = {}
    for key in ("metrics", "test", "test_without_cross_split_duplicates", "operating_point", "dice_lungs", "summary"):
        value = report.get(key)
        if isinstance(value, dict):
            recorded.update(numeric_metrics(value, key))
    accuracy = (report.get("metrics") or {}).get("accuracy")
    classes = report.get("per_class") or (report.get("metrics") or {}).get("per_class") or []
    rows = classes.values() if isinstance(classes, dict) else classes
    precision = [row.get("precision", row.get("ppv", row.get("positive_predictive_value"))) for row in rows]
    precision_scope = "recorded_classes"
    if not precision and (report.get("metrics") or {}).get("precision_ppv") is not None:
        precision = [report["metrics"]["precision_ppv"]]
        precision_scope = "positive_class_only"
    defined = [value for value in precision if isinstance(value, (float, int)) and math.isfinite(value)]
    minimum = min(defined) if defined else None
    complete_precision = bool(precision) and len(defined) == len(precision)
    status = "TASK_SPECIFIC_METRICS_REQUIRED"
    if "classification" in task:
        status = "MISSING_ACCURACY_OR_PRECISION"
        if (accuracy is not None and accuracy <= 0.98) or (minimum is not None and minimum <= 0.98):
            status = "BELOW_REQUESTED_POINT_TARGET"
        elif accuracy is not None and complete_precision:
            status = "POINT_TARGET_EXCEEDED_REQUIRES_INDEPENDENT_EVALUATION"
    return {"target": 0.98, "status": status, "recorded_accuracy": accuracy,
            "minimum_recorded_class_precision": minimum, "class_precision_complete": complete_precision,
            "precision_scope": precision_scope,
            "aggregate_metrics": recorded, "independently_verified_above_target": False}


def build_review(source_dir: Path, root: Path = ROOT) -> dict:
    uploads = inspect_uploads(source_dir)
    evidence = audit(root)
    models = []
    for row in evidence["models"]:
        report = json_file(local_path(root, row["report_path"])) if row["report_sha256"] else {}
        models.append({key: row[key] for key in (
            "model_id", "task", "registry_status", "checkpoint_integrity", "checkpoint_sha256_actual",
            "report_path", "report_sha256", "binding_issues", "sample_count", "patient_count",
            "measurement_origin", "runtime", "eligibility", "limitations",
        )} | {"performance": performance_summary(report, row["task"])})
    return {"schema_version": "medtwin.upload-review.v1", "recorded_at": datetime.now(timezone.utc).isoformat(),
            "code_revision": evidence["code_revision"], "working_tree_dirty": evidence["working_tree_dirty"],
            "registry_sha256": evidence["registry_sha256"], "uploads": uploads,
            "requirements": requirement_paths(root), "models": models, "model_summary": evidence["summary"],
            "performance_status_counts": dict(Counter(row["performance"]["status"] for row in models)),
            "all_models_above_98_verified": False, "new_training_runs": 0,
            "scope": "Document inventory, declared requirement paths and historical aggregate model evidence. Current software execution is recorded in separate test receipts."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Choose a fresh audit directory")
    review = build_review(args.source_dir)
    output.mkdir(parents=True, exist_ok=False)
    (output / "review.json").write_text(json.dumps(review, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    lines = ["# Supplied-document and model review", "", review["scope"], "",
             f"Read {review['uploads']['read_count']} of {review['uploads']['requested_count']} supplied files, containing {review['uploads']['unique_content_count']} distinct documents.", "",
             "| Model | Task | Recorded accuracy | Lowest recorded class precision | Assessment |",
             "| --- | --- | --- | --- | --- |"]
    for row in review["models"]:
        performance = row["performance"]
        lines.append(f"| {row['model_id']} | {row['task']} | {performance['recorded_accuracy']} | {performance['minimum_recorded_class_precision']} | {performance['status']} |")
    (output / "MODEL_REVIEW.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"uploads_read": review["uploads"]["read_count"], "distinct_documents": review["uploads"]["unique_content_count"],
                      "models": len(review["models"]), "performance": review["performance_status_counts"]}))
    return 0 if review["uploads"]["read_count"] == len(UPLOAD_NAMES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
