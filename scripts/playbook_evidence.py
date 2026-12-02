"""Record isolated pytest runs and verify the playbook's software evidence.

No external service, clinical, rights or deployment gate is cleared by this tool.
Inputs are evidence, never commands to execute. Only `record` executes pytest.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CATALOG = "docs/implementation/playbook/work-orders.json"
SUFFIXES = {".py", ".ps1", ".ts", ".tsx", ".mjs", ".js", ".json", ".yml", ".yaml", ".toml", ".css", ".html", ".txt", ".md", ".cff"}


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def canonical_hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def contained(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or "\\" in relative or Path(relative).is_absolute() or ":" in relative or ".." in Path(relative).parts:
        raise ValueError("RELATIVE_EVIDENCE_PATH_REQUIRED")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("EVIDENCE_FILE_UNAVAILABLE")
    return path


def source_snapshot(root=ROOT) -> dict:
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                            capture_output=True, check=True, timeout=20)
    paths = set(result.stdout.decode("utf-8").split("\0")) - {""}
    prefixes = ("backend/", "src/", "ml_training/", "scripts/", "model_registry/", "dataset_registry/", "rights_registry/", "tools/", ".github/", "public/anatomy/", "docs/release/", "docs/validation/models/")
    return {name: digest(contained(root, name)) for name in sorted(paths)
            if (name.startswith(prefixes) or name in {CATALOG, "package.json", "package-lock.json", "vite.config.ts", "pytest.ini"})
            and Path(name).suffix in SUFFIXES and (root / name).is_file()}


def artifact(root: Path, reference: dict) -> bytes:
    path = contained(root, reference["path"])
    if path.stat().st_size > 32*1024**2 or digest(path) != reference["sha256"]:
        raise ValueError("EVIDENCE_ARTIFACT_HASH_MISMATCH_OR_TOO_LARGE")
    return path.read_bytes()


def junit_counts(raw: bytes) -> tuple[dict, set[str]]:
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("XML_DECLARATIONS_REFUSED")
    document = ET.fromstring(raw)
    if document.tag not in {"testsuite", "testsuites"}:
        raise ValueError("JUNIT_ROOT_REQUIRED")
    counts = {name: 0 for name in ("passed", "failed", "errors", "skipped")}
    tests = set()
    seen = set()
    for test in document.iter("testcase"):
        if not test.get("name") or not test.get("classname"):
            raise ValueError("JUNIT_TEST_ID_REQUIRED")
        identity = (test.get("classname"), test.get("name"))
        if identity in seen:
            raise ValueError("DUPLICATE_JUNIT_TEST_ID")
        seen.add(identity)
        state = "errors" if test.find("error") is not None else "failed" if test.find("failure") is not None else "skipped" if test.find("skipped") is not None else "passed"
        counts[state] += 1
        if state == "passed":
            tests.add(test.get("classname") + "." + test.get("name").split("[", 1)[0])
    if not sum(counts.values()):
        raise ValueError("JUNIT_HAS_NO_TESTS")
    return counts, tests


def verify_record(record: dict, snapshot: dict, root=ROOT) -> dict:
    blockers = []
    counts, tests = {}, set()
    try:
        if record["schema_version"] != "medtwin.test-evidence.v1":
            raise ValueError("EVIDENCE_SCHEMA_UNSUPPORTED")
        if type(record["exit_code"]) is not int or record["exit_code"] != 0:
            blockers.append("PROCESS_EXIT_NOT_ZERO")
        if record["source_snapshot"] != snapshot or record["source_snapshot_sha256"] != canonical_hash(snapshot):
            blockers.append("STALE_OR_INCOMPLETE_SOURCE_SNAPSHOT")
        if record.get("source_unchanged_during_run") is not True:
            blockers.append("SOURCE_CHANGED_DURING_TESTS")
        artifact(root, record["log"])
        counts, tests = junit_counts(artifact(root, record["junit"]))
        if any(counts[k] for k in ("failed", "errors", "skipped")):
            blockers.append("FAILED_ERRORED_OR_SKIPPED_TESTS")
    except (KeyError, TypeError, ValueError, OSError, ET.ParseError):
        blockers.append("INVALID_OR_UNBOUND_TEST_EVIDENCE")
    return {"valid": not blockers, "blockers": sorted(set(blockers)), "counts": counts,
            "passed_test_ids": sorted(tests) if not blockers else []}


def matrix(catalog: dict, records: list[dict], snapshot: dict, root=ROOT) -> dict:
    if catalog.get("schema_version") != "medtwin.playbook-catalog.v1":
        raise ValueError("CATALOG_SCHEMA_UNSUPPORTED")
    expected = {"MT-000", "MT-005", "MT-010", *{f"MT-{i:03}" for i in range(20, 201, 10)}, "MT-075"}
    tasks = catalog.get("work_orders", [])
    if len(tasks) != len(expected) or {t["id"] for t in tasks} != expected:
        raise ValueError("PLAYBOOK_WORK_ORDERS_MISSING_OR_DUPLICATE")
    evidence = [verify_record(record, snapshot, root) for record in records]
    passed = set().union(*(set(item["passed_test_ids"]) for item in evidence))
    rows = []
    for task in tasks:
        missing_sources = [name for name in task["sources"] if name not in snapshot]
        missing_tests = sorted(set(task["required_test_ids"]) - passed)
        state = "BLOCKED_MISSING_SOURCE" if missing_sources else "LOCALLY_VERIFIED" if task["required_test_ids"] and not missing_tests else "IMPLEMENTED_UNVERIFIED"
        gates = list(task["external_gates"])
        rows.append({"id": task["id"], "title": task["title"], "software_state": state,
                     "completion_state": "BLOCKED" if gates or state != "LOCALLY_VERIFIED" else "DONE",
                     "missing_sources": missing_sources, "missing_tests": missing_tests, "external_gates": gates,
                     "api_routes": task.get("api_routes", []), "source_sha256": {name: snapshot[name] for name in task["sources"] if name in snapshot}})
    return {"schema_version": "medtwin.playbook-matrix.v1", "source_snapshot_sha256": canonical_hash(snapshot),
            "work_orders": rows, "evidence": evidence,
            "programme_complete": all(r["completion_state"] == "DONE" for r in rows), "clinical_approval": False,
            "scope": "Hash-bound local software evidence only; no legal, independent scientific, hosted CI or deployment approval is inferred."}


def record_run(targets: list[str], output: Path, root=ROOT, runner="pytest") -> int:
    for name in targets:
        path = contained(root, name)
        if runner == "pytest" and (not (name.startswith("backend/tests/") or name.startswith("scripts/tests/")) or path.suffix != ".py"):
            raise ValueError("EXPLICIT_TEST_FILES_REQUIRED")
        if runner == "browser" and (not name.startswith("tools/browser-qa/e2e/") or not name.endswith(".spec.mjs")):
            raise ValueError("EXPLICIT_BROWSER_TEST_FILES_REQUIRED")
    output = output.resolve()
    if not output.is_relative_to(root.resolve()):
        raise ValueError("REPOSITORY_EVIDENCE_DESTINATION_REQUIRED")
    output.mkdir(parents=True, exist_ok=False)
    snapshot = source_snapshot(root)
    command = [sys.executable, "-m", "pytest", *targets, "-q", f"--junitxml={output / 'junit.xml'}"]
    cwd = root
    environment = dict(os.environ)
    if runner == "browser":
        cwd = root / "tools/browser-qa"
        command = ["node", "node_modules/@playwright/test/cli.js", "test", *[name.removeprefix("tools/browser-qa/") for name in targets], "--reporter=list,junit"]
        environment["PLAYWRIGHT_JUNIT_OUTPUT_FILE"] = str(output / "junit.xml")
        # Each run receives isolated encrypted application storage from the existing config.
        environment["MEDTWIN_E2E_STATE"] = str(output / "browser-state")
        environment["MEDTWIN_E2E_PYTHON"] = sys.executable
    started = time.monotonic()
    with (output / "pytest.log").open("wb") as log:
        run = subprocess.run(command, cwd=cwd, env=environment, stdout=log, stderr=subprocess.STDOUT)
    record = {"schema_version": "medtwin.test-evidence.v1", "runner": runner, "recorded_at": datetime.now(timezone.utc).isoformat(),
              "command": [runner, *targets],
              "exit_code": run.returncode, "seconds": time.monotonic()-started, "source_snapshot": snapshot,
              "source_snapshot_sha256": canonical_hash(snapshot), "source_unchanged_during_run": snapshot == source_snapshot(root)}
    for key, filename in (("log", "pytest.log"), ("junit", "junit.xml")):
        path = output / filename
        record[key] = {"path": path.relative_to(root).as_posix(), "sha256": digest(path)} if path.is_file() else {}
    with (output / "record.json").open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2); handle.write("\n")
    print(json.dumps({"exit_code": run.returncode, "source_unchanged": record["source_unchanged_during_run"],
                      "record": (output / "record.json").relative_to(root).as_posix()}))
    return run.returncode if run.returncode else 0 if record["source_unchanged_during_run"] else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    record = commands.add_parser("record")
    record.add_argument("--target", action="append", required=True)
    record.add_argument("--runner", choices=["pytest", "browser"], default="pytest")
    record.add_argument("--output", type=Path, required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--record", type=Path, action="append", default=[])
    verify.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "record":
        return record_run(args.target, args.output, runner=args.runner)
    result = matrix(json.loads((ROOT / CATALOG).read_text(encoding="utf-8")),
                    [json.loads(p.read_text(encoding="utf-8")) for p in args.record], source_snapshot())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2); handle.write("\n")
    print(json.dumps({"programme_complete": result["programme_complete"], "work_orders": len(result["work_orders"]),
                      "locally_verified": sum(r["software_state"] == "LOCALLY_VERIFIED" for r in result["work_orders"])}))
    return 0 if result["programme_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
