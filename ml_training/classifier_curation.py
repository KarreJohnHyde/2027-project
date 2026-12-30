"""Curate a classifier manifest from its native-RGB pixel audit, without editing the canonical manifest or any test row.

Integrity rule (owner's standing approval of 9 December 2026 for leakage and duplicate corrections):
  * a set of identical native-RGB images that spans more than one split, or carries more than one label, loses all of
    its training and validation rows; its test rows stay exactly as they are, because the test split is sealed;
  * every other row is kept, in the original order.
The output is a new manifest plus a derived pixel audit for it, built from the parent audit's per-row records (pixels are
not re-read), so classification_development's pixel gate binds the curated manifest exactly as it binds a fresh audit.

Usage: python -m ml_training.classifier_curation --audit REPORT --manifest SAMPLES.csv --output-manifest NEW.csv
           --output-audit-directory DIR
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ml_training.common import read_samples, sha256_file

SCHEMA = "medtwin.classifier-pixel-audit.v1"


def identity(record):
    return record.get("width"), record.get("height"), record["training_rgb_sha256"]


def removals(records):
    """Row indices to drop: development rows of identical-pixel sets that cross splits or carry conflicting labels."""
    sets = defaultdict(list)
    for record in records: sets[identity(record)].append(record)
    dropped, reasons = set(), {}
    for members in sets.values():
        splits, labels = {r["split"] for r in members}, {r.get("label") for r in members}
        reason = "CROSS_SPLIT_IDENTICAL_PIXELS" if len(splits) > 1 else "IDENTICAL_PIXELS_CONFLICTING_LABELS" if len(labels) > 1 else None
        if reason is None: continue
        for record in members:
            if record["split"] != "test":
                dropped.add(record["row_index"]); reasons[record["row_index"]] = reason
    return dropped, reasons


def summarize(records):
    sets = defaultdict(list)
    for record in records: sets[identity(record)].append(record)
    duplicate = [m for m in sets.values() if len(m) > 1]
    view = lambda m: {"training_rgb_sha256": m[0]["training_rgb_sha256"], "rows": [{k: r.get(k) for k in
             ("row_index", "entry", "path", "split", "group_id", "label", "source_sha256")} for r in m],
             "distinct_file_sha256": len({r["source_sha256"] for r in m})}
    return {"duplicate_sets": [view(m) for m in duplicate],
            "cross_split_sets": [view(m) for m in duplicate if len({r["split"] for r in m}) > 1],
            "within_task_label_conflicts": [view(m) for m in duplicate if len({r.get("label") for r in m}) > 1]}


def curate(audit_path: Path, manifest: Path, output_manifest: Path, output_directory: Path) -> dict:
    report = json.loads(audit_path.read_text(encoding="utf-8"))
    if report.get("schema_version") != SCHEMA: raise ValueError("SUPPORTED_PIXEL_AUDIT_REQUIRED")
    items = [item for item in report["manifests"] if Path(item["manifest"]).resolve() == manifest.resolve()]
    if len(items) != 1: raise ValueError("EXACT_PIXEL_AUDIT_MANIFEST_REQUIRED")
    item = items[0]
    if item["manifest_sha256"] != sha256_file(manifest): raise ValueError("PIXEL_AUDIT_MANIFEST_CHANGED")
    records_path = Path(item["records_path"])
    if sha256_file(records_path) != item["records_sha256"]: raise ValueError("PIXEL_AUDIT_RECEIPT_CHANGED")
    rows = read_samples(manifest)
    records = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(records) != len(rows) or any(r["row_index"] != i or r["entry"] != rows[i]["entry"] or r["split"] != rows[i]["split"]
                                         for i, r in enumerate(records)):
        raise ValueError("PIXEL_AUDIT_ROW_IDENTITY_MISMATCH")
    dropped, reasons = removals(records)
    if output_manifest.exists() or output_directory.exists(): raise FileExistsError("CURATION_OUTPUT_EXISTS")
    kept_rows = [row for i, row in enumerate(rows) if i not in dropped]
    kept_records = []
    for new_index, record in enumerate(r for r in records if r["row_index"] not in dropped):
        kept_records.append({**record, "row_index": new_index})
    output_manifest.parent.mkdir(parents=True, exist_ok=True)
    with output_manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader(); writer.writerows(kept_rows)
    output_directory.mkdir(parents=True)
    new_records = output_directory / "records.jsonl"
    new_records.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in kept_records), encoding="utf-8")
    findings = summarize(kept_records)
    findings_path = output_directory / "identity-findings.json"
    findings_path.write_text(json.dumps(findings, indent=1), encoding="utf-8")
    removed = [{"parent_row_index": i, "entry": rows[i]["entry"], "split": rows[i]["split"], "group_id": rows[i].get("group_id"),
                "reason": reasons[i]} for i in sorted(dropped)]
    new_item = {**{k: v for k, v in item.items() if k not in ("manifest", "manifest_sha256", "rows", "statuses", "records_path",
                "records_sha256", "identity_findings_path", "identity_findings_sha256", "pixel_duplicate_sets",
                "cross_split_pixel_duplicate_sets", "cross_split_sets_with_different_file_bytes", "within_task_label_conflict_sets")},
                "manifest": str(output_manifest.resolve()), "manifest_sha256": sha256_file(output_manifest), "source_manifest_unchanged": True,
                "rows": len(kept_rows), "statuses": {"DECODED": len(kept_rows)}, "failed_or_deferred_rows": [],
                "records_path": str(new_records.resolve()), "records_sha256": sha256_file(new_records),
                "identity_findings_path": str(findings_path.resolve()), "identity_findings_sha256": sha256_file(findings_path),
                "pixel_duplicate_sets": len(findings["duplicate_sets"]),
                "cross_split_pixel_duplicate_sets": len(findings["cross_split_sets"]),
                "within_task_label_conflict_sets": len(findings["within_task_label_conflicts"])}
    derived = {"schema_version": SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(), "derived_from": {
                   "audit": str(audit_path.resolve()), "audit_sha256": sha256_file(audit_path), "manifest": str(manifest.resolve()),
                   "manifest_sha256": item["manifest_sha256"], "records_sha256": item["records_sha256"],
                   "curation_code_sha256": sha256_file(Path(__file__)), "pixels_reread": False},
               "rule": (__doc__ or "").split("Usage:")[0].strip(), "removed_rows": removed, "manifests": [new_item],
               "notice": "Derived from the parent audit's per-row records; no image was re-read and no test row was changed."}
    report_path = output_directory / "report.json"
    report_path.write_text(json.dumps(derived, indent=1), encoding="utf-8")
    return {"report": str(report_path), "report_sha256": sha256_file(report_path), "manifest_sha256": new_item["manifest_sha256"],
            "kept_rows": len(kept_rows), "removed_rows": len(removed),
            "removed_by_split": {s: sum(r["split"] == s for r in removed) for s in ("train", "val")},
            "remaining_cross_split_sets": new_item["cross_split_pixel_duplicate_sets"],
            "remaining_label_conflict_sets": new_item["within_task_label_conflict_sets"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-manifest", type=Path, required=True)
    parser.add_argument("--output-audit-directory", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(curate(args.audit, args.manifest, args.output_manifest, args.output_audit_directory), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
