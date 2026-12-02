"""Reconcile execution receipts with the current checkout (read-only).

For every receipt given (default: the 2026-11-16/17 implementation and QA receipts) this records:
- whether its declared source snapshot equals the current one (scripts/playbook_evidence.source_snapshot);
- every cited artifact ({"path", "sha256"} objects and {path: sha256} maps): present, and current hash equal;
- every cited test-evidence record checked for integrity against the snapshot it was recorded with
  (playbook_evidence.verify_record: exit code, unchanged source during the run, log/JUnit hashes, no failures, errors
  or skips), plus the file-level drift between that recorded snapshot and the current checkout;
- the open items each receipt itself declares (findings, blocked models, external gates).

Nothing is executed except hashing and the git file listing; no receipt or artifact is modified.

    python scripts/reconcile_receipts.py --output artifacts/NEW-reconciliation/receipts.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import playbook_evidence as evidence  # noqa: E402

DEFAULT_RECEIPTS = (
    "docs/implementation/2026-11-16/EXECUTION_REPORT.json",
    "docs/implementation/2026-11-16/EXPANSION_EXECUTION.json",
    "docs/implementation/2026-11-16/PLAYBOOK_EXECUTION.json",
    "docs/implementation/2026-11-16/ADVANCED_EXECUTION.json",
    "docs/implementation/2026-11-17/EXECUTION.json",
    "docs/implementation/2026-11-17/INTEGRATION_EXECUTION.json",
    "docs/qa/2026-11-17/EXECUTION.json",
)
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def relative_file(name: str) -> Path | None:
    if not isinstance(name, str) or "\\" in name or ":" in name or name.startswith("/") or ".." in Path(name).parts:
        return None
    path = (ROOT / name).resolve()
    return path if path.is_relative_to(ROOT) else None


def walk(value, trail=()):
    """Yields (trail, node) for every dict and list element."""
    yield trail, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, trail + (str(key),))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, trail + (str(index),))


def cited_artifacts(receipt) -> list[dict]:
    found = {}
    for trail, node in walk(receipt):
        if isinstance(node, dict) and isinstance(node.get("path"), str) and isinstance(node.get("sha256"), str) and HEX64.match(node["sha256"]):
            found.setdefault(node["path"], {"path": node["path"], "recorded_sha256": node["sha256"], "cited_at": ".".join(trail)})
        elif isinstance(node, dict) and node and all(isinstance(k, str) and "/" in k for k in node) \
                and all(isinstance(v, str) and HEX64.match(v) for v in node.values()):
            for name, digest in node.items():
                found.setdefault(name, {"path": name, "recorded_sha256": digest, "cited_at": ".".join(trail)})
    rows = []
    for item in found.values():
        path = relative_file(item["path"])
        present = bool(path and path.is_file())
        current = sha256(path) if present else None
        rows.append({**item, "present": present, "current_sha256_matches": current == item["recorded_sha256"],
                     **({"current_sha256": current} if present and current != item["recorded_sha256"] else {})})
    return sorted(rows, key=lambda row: row["path"])


def cited_records(receipt) -> list[str]:
    names = set()
    for _trail, node in walk(receipt):
        if isinstance(node, str) and node.endswith("/record.json"):
            names.add(node)
        elif isinstance(node, dict) and isinstance(node.get("path"), str) and node["path"].endswith("/record.json"):
            names.add(node["path"])
    return sorted(names)


def declared_snapshots(receipt) -> list[str]:
    values = set()
    for trail, node in walk(receipt):
        if trail and trail[-1].endswith("snapshot_sha256") and isinstance(node, str) and HEX64.match(node):
            values.add(node)
    return sorted(values)


def drift(recorded: dict, current: dict) -> dict:
    """File-level difference between a recorded source snapshot and the current one."""
    return {"added": sorted(set(current) - set(recorded)), "removed": sorted(set(recorded) - set(current)),
            "changed": sorted(name for name in set(recorded) & set(current) if recorded[name] != current[name])}


def declared_open_items(receipt) -> dict:
    items = {}
    for key in ("remaining_model_blocks", "remaining_requirements", "release_decision", "next_actions"):
        if key in receipt:
            items[key] = receipt[key]
    findings = [f for f in receipt.get("findings", []) if isinstance(f, dict) and f.get("status") != "CLOSED"]
    if findings:
        items["open_findings"] = findings
    for key in ("programme_complete", "clinical_validation", "all_catalogue_models_verified_working", "committed", "pushed"):
        if key in receipt:
            items[key] = receipt[key]
    return items


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--receipt", action="append", help="Receipt path relative to the repository (repeatable).")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    snapshot = evidence.source_snapshot(ROOT)
    current = evidence.canonical_hash(snapshot)
    results = []
    for name in args.receipt or DEFAULT_RECEIPTS:
        path = relative_file(name)
        if not path or not path.is_file():
            results.append({"receipt": name, "present": False})
            continue
        receipt = json.loads(path.read_text(encoding="utf-8"))
        records = []
        for record_name in cited_records(receipt):
            record_path = relative_file(record_name)
            if not record_path or not record_path.is_file():
                records.append({"record": record_name, "present": False})
                continue
            record = json.loads(record_path.read_text(encoding="utf-8"))
            recorded = record.get("source_snapshot") if isinstance(record.get("source_snapshot"), dict) else {}
            # Integrity against the snapshot the record itself declares; drift is reported separately.
            check = evidence.verify_record(record, recorded, ROOT)
            difference = drift(recorded, snapshot) if recorded else None
            records.append({"record": record_name, "present": True, "runner": record.get("runner"), "recorded_at": record.get("recorded_at"),
                            "command": record.get("command"), "recorded_snapshot_sha256": record.get("source_snapshot_sha256"),
                            "integrity_valid": check["valid"], "integrity_blockers": check["blockers"], "counts": check["counts"],
                            "source_drift_since_record": difference,
                            "identical_to_current_source": bool(recorded) and not any((difference or {}).values())})
        artifacts = cited_artifacts(receipt)
        snapshots = declared_snapshots(receipt)
        full = receipt.get("source_files_at_snapshot") if isinstance(receipt.get("source_files_at_snapshot"), dict) else None
        results.append({
            "receipt": name, "present": True, "receipt_sha256": sha256(path), "schema_version": receipt.get("schema_version"),
            "state": receipt.get("state") or receipt.get("outcome") or receipt.get("release_decision"),
            "declared_snapshot_sha256": snapshots, "matches_current_source": current in snapshots,
            **({"source_drift_since_receipt": drift(full, snapshot)} if full else {}),
            "artifacts_cited": len(artifacts), "artifacts_missing": [a["path"] for a in artifacts if not a["present"]],
            "artifacts_changed": [a["path"] for a in artifacts if a["present"] and not a["current_sha256_matches"]],
            "artifacts": artifacts, "evidence_records": records, "declared_open_items": declared_open_items(receipt)})
    report = {"schema_version": "medtwin.receipt-reconciliation.v1", "generated_at": datetime.now(timezone.utc).isoformat(),
              "current_source_snapshot_sha256": current, "current_source_files": len(snapshot), "receipts": results,
              "scope": "Hash and evidence-record reconciliation only. No test was re-executed by this tool; see the report for newly executed checks."}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    for row in results:
        if not row["present"]:
            print(f"MISSING  {row['receipt']}")
            continue
        intact = sum(r.get("integrity_valid", False) for r in row["evidence_records"])
        drifted = sorted({name for r in row["evidence_records"] for kind in ("added", "removed", "changed")
                          for name in ((r.get("source_drift_since_record") or {}).get(kind) or [])})
        print(f"{'CURRENT' if row['matches_current_source'] else 'HISTORIC'}  {row['receipt']}  state={row['state']}  "
              f"artifacts={row['artifacts_cited']} missing={len(row['artifacts_missing'])} changed={len(row['artifacts_changed'])}  "
              f"records intact={intact}/{len(row['evidence_records'])}  drift since records={drifted[:6]}{'...' if len(drifted) > 6 else ''}")
    print(json.dumps({"current_source_snapshot_sha256": current, "output": str(args.output)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
