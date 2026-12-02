"""Run every Python test with real workstation integrations and reject every skip.

Requires an explicitly disposable PostgreSQL database in MEDTWIN_TEST_POSTGRES_URL,
the existing WSL NLP environments, and local research artifacts. No downloads,
registrations, clinical activation or test exclusions are performed.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.playbook_evidence import canonical_hash, digest, junit_counts, source_snapshot


def accept_counts(counts, process_exit):
    return process_exit == 0 and counts.get("passed", 0) > 0 and all(counts.get(key, 0) == 0 for key in ("failed", "errors", "skipped"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--disposable-postgres-attested", action="store_true")
    args = parser.parse_args()
    if not args.disposable_postgres_attested or not os.environ.get("MEDTWIN_TEST_POSTGRES_URL"):
        parser.error("An attested disposable MEDTWIN_TEST_POSTGRES_URL is required; existing application data must not be used")
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT / "artifacts"):
        parser.error("Provide a new directory under artifacts")
    output.mkdir(parents=True, exist_ok=False)
    snapshot = source_snapshot(); started = time.monotonic()
    environment = {**os.environ, "MEDTWIN_TEST_WSL": "1", "MEDTWIN_TEST_RADGRAPH": "1",
                   "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    command = [sys.executable, "-m", "pytest", "backend/tests", "scripts/tests", "-q", "-rs", f"--junitxml={output / 'junit.xml'}"]
    with (output / "pytest.log").open("wb") as log:
        run = subprocess.run(command, cwd=ROOT, env=environment, stdout=log, stderr=subprocess.STDOUT)
    counts, _ = junit_counts((output / "junit.xml").read_bytes())
    unchanged = snapshot == source_snapshot()
    accepted = accept_counts(counts, run.returncode) and unchanged
    record = {"schema_version": "medtwin.test-evidence.v1", "runner": "pytest",
              "recorded_at": datetime.now(timezone.utc).isoformat(), "command": ["pytest", "backend/tests", "scripts/tests", "-q", "-rs"],
              "exit_code": run.returncode, "seconds": time.monotonic() - started, "counts": counts,
              "source_snapshot": snapshot, "source_snapshot_sha256": canonical_hash(snapshot), "source_unchanged_during_run": unchanged,
              "all_integrations_required": True, "skip_accepted": False, "accepted": accepted,
              "clinical_validation": False}
    for key, filename in [("log", "pytest.log"), ("junit", "junit.xml")]:
        path = output / filename; record[key] = {"path": path.relative_to(ROOT).as_posix(), "sha256": digest(path)}
    (output / "record.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"accepted": accepted, "counts": counts, "source_unchanged": unchanged}))
    return 0 if accepted else 1


if __name__ == "__main__": raise SystemExit(main())
