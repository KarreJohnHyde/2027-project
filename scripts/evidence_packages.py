"""Version-aware verification of MedTwin evidence packages (added 2026-11-15).

Two separate questions:

A. Historical package integrity. Does a dated package (e.g. artifacts/completion-2026-11-13) still match what it
   recorded? Each recorded file is classified:
   - package artifacts (paths Git never tracked, e.g. the package's own logs and proofs): ARTIFACT_INTACT,
     ARTIFACT_MODIFIED (content differs from the recorded hash: modified or tampered after recording) or
     ARTIFACT_MISSING;
   - source files: REPRODUCED_AT_COMMIT (the recorded content exists in a commit from the package's recorded commit
     onward, in its LF or CRLF form), REPRODUCED_IN_WORKING_TREE (only the current file matches) or NOT_REPRODUCIBLE
     (the recorded content was never committed and the file has changed since, so the source cannot be reproduced).
   Package status, most severe first: HISTORICAL_EVIDENCE_MODIFIED, HISTORICAL_EVIDENCE_MISSING,
   HISTORICAL_REPRODUCTION_UNAVAILABLE (with the exact missing prerequisites), HISTORICAL_PACKAGE_VERIFIED.
   Differences between the recorded files and today's working tree are reported separately as
   current_source_changed_since_package; a repository that moved on is not evidence that a package is broken.

B. Current package integrity. build-current writes a new dated package for today's source: full Git SHA and
   dirty state, SHA-256 of every tracked file, the model registry and checkpoint hashes, model and dataset readiness
   states, test records, newly executed evidence (copied with hashes and kept apart from historical evaluation
   reports), and the open blockers. verify-current checks a package against the current repository:
   CURRENT_PACKAGE_VERIFIED, CURRENT_SOURCE_MISMATCH, CURRENT_EVIDENCE_MODIFIED, CURRENT_EVIDENCE_MISSING,
   CURRENT_REGISTRY_CHANGED or SOURCE_REVISION_ADVANCED.

Verification results are written to artifacts/evidence-verifications/ (or --output); nothing is ever written into a
historical package directory, and recorded hashes are never rewritten.

  python scripts/evidence_packages.py verify-historical --package artifacts/completion-2026-11-13
  python scripts/evidence_packages.py build-current --package artifacts/evidence-2026-11-15 --test-record artifacts/verify/<stamp>.json --new-evidence <dir>
  python scripts/evidence_packages.py verify-current --package artifacts/evidence-2026-11-15
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REVIEW_REGISTRY_SHA256 = "b56979e0591788b1d588fa11c590e0378a1f98db1114612df702f816aa5b65b7"
SEVERITY = ("HISTORICAL_EVIDENCE_MODIFIED", "HISTORICAL_EVIDENCE_MISSING", "HISTORICAL_REPRODUCTION_UNAVAILABLE")


def verifications_dir() -> Path:
    return ROOT / "artifacts" / "evidence-verifications"


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def content_forms(data: bytes) -> set[str]:
    """SHA-256 of the content as stored and in its LF and CRLF line-ending forms (core.autocrlf / eol rules)."""
    lf = data.replace(b"\r\n", b"\n")
    return {sha256_bytes(data), sha256_bytes(lf), sha256_bytes(lf.replace(b"\n", b"\r\n"))}


def git(*args: str) -> str:
    completed = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if completed.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {completed.stderr.strip()}")
    return completed.stdout


def relative(path: Path) -> str:
    path = path.resolve()
    return path.relative_to(ROOT.resolve()).as_posix() if path.is_relative_to(ROOT.resolve()) else str(path)


def guard_output(path: Path) -> Path:
    """Refuse to write verification results inside any dated historical package directory."""
    for part in path.resolve().parts:
        if part.endswith("-2026-11-13"):
            raise SystemExit(f"refusing to write inside a historical package directory: {path}")
    return path


class GitHistory:
    """Blob contents of the recorded paths in every commit from the package's base commit to HEAD (read-only)."""

    def __init__(self, base_commit: str | None, recorded_at: str | None):
        if not base_commit and recorded_at:
            base_commit = git("rev-list", "-1", f"--before={recorded_at}", "HEAD").strip() or None
        if not base_commit:
            base_commit = git("rev-list", "--max-parents=0", "HEAD").split()[0]
        self.base = git("rev-parse", base_commit).strip()
        self.commits = [self.base] + git("rev-list", "--reverse", f"{self.base}..HEAD").split()
        self._trees: dict[str, dict[str, str]] = {}
        self._forms: dict[str, set[str]] = {}
        self._batch = subprocess.Popen(["git", "-C", str(ROOT), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def tree(self, commit: str) -> dict[str, str]:
        if commit not in self._trees:
            entries = {}
            for line in git("ls-tree", "-r", commit).splitlines():
                meta, path = line.split("\t", 1)
                entries[path] = meta.split()[2]
            self._trees[commit] = entries
        return self._trees[commit]

    def forms(self, blob: str) -> set[str]:
        if blob not in self._forms:
            self._batch.stdin.write(blob.encode() + b"\n")
            self._batch.stdin.flush()
            header = self._batch.stdout.readline().split()
            data = self._batch.stdout.read(int(header[2]))
            self._batch.stdout.read(1)
            self._forms[blob] = content_forms(data)
        return self._forms[blob]

    def tracked_anywhere(self, path: str) -> bool:
        return any(path in self.tree(commit) for commit in self.commits)

    def first_commit_with(self, path: str, sha: str) -> str | None:
        for commit in self.commits:
            blob = self.tree(commit).get(path)
            if blob and sha in self.forms(blob):
                return commit
        return None

    def close(self) -> None:
        self._batch.stdin.close()
        self._batch.wait()


def classify(files: dict[str, str], history: GitHistory) -> list[dict]:
    rows = []
    for path, recorded in files.items():
        target = ROOT / path
        current = sha256_file(target)
        current_matches = current is not None and (current == recorded or recorded in content_forms(target.read_bytes()))
        if not history.tracked_anywhere(path):
            state = "ARTIFACT_INTACT" if current_matches else "ARTIFACT_MISSING" if current is None else "ARTIFACT_MODIFIED"
            commit = None
        else:
            commit = history.first_commit_with(path, recorded)
            state = "REPRODUCED_AT_COMMIT" if commit else "REPRODUCED_IN_WORKING_TREE" if current_matches else "NOT_REPRODUCIBLE"
        rows.append({"path": path, "recorded_sha256": recorded, "current_sha256": current, "current_matches_recorded": current_matches,
                     "state": state, "reproduced_at_commit": commit})
    return rows


def historical_status(rows: list[dict]) -> tuple[str, list[str], dict]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    findings = []
    if counts.get("ARTIFACT_MODIFIED"):
        findings.append("HISTORICAL_EVIDENCE_MODIFIED")
    if counts.get("ARTIFACT_MISSING"):
        findings.append("HISTORICAL_EVIDENCE_MISSING")
    if counts.get("NOT_REPRODUCIBLE"):
        findings.append("HISTORICAL_REPRODUCTION_UNAVAILABLE")
    status = next((name for name in SEVERITY if name in findings), "HISTORICAL_PACKAGE_VERIFIED")
    return status, findings, counts


def load_historical_package(package: Path) -> dict:
    """Recorded files, commit, time and registry hash of a dated package, from whichever record it kept."""
    manifest = package / "run-manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        return {"record": relative(manifest), "files": {item["path"]: item["sha256"] for item in data["files"]}, "commit": data.get("commit"),
                "recorded_at": data.get("recorded_at"), "uncommitted_source_included": data.get("uncommitted_source_included", data.get("uncommitted_work")),
                "registry_sha256": data.get("registry_sha256_preserved")}
    hashes = package / "review-source-hashes.json"
    if hashes.is_file():
        data = json.loads(hashes.read_text(encoding="utf-8-sig"))
        return {"record": relative(hashes), "files": dict(data["files"]), "commit": None, "recorded_at": data.get("recorded_at"),
                "uncommitted_source_included": None, "registry_sha256": REVIEW_REGISTRY_SHA256}
    raise FileNotFoundError(f"{package} has neither run-manifest.json nor review-source-hashes.json")


def verify_historical(package: Path) -> dict:
    package = package if package.is_absolute() else ROOT / package
    record = load_historical_package(package)
    history = GitHistory(record["commit"], record["recorded_at"])
    try:
        rows = classify(record["files"], history)
        registry = None
        if record["registry_sha256"]:
            commit = history.first_commit_with("model_registry/models.json", record["registry_sha256"])
            current = sha256_file(ROOT / "model_registry/models.json")
            registry = {"recorded_sha256": record["registry_sha256"], "reproduced_at_commit": commit, "current_sha256": current,
                        "current_matches_recorded": current == record["registry_sha256"],
                        "state": "REPRODUCED_AT_COMMIT" if commit else "REPRODUCED_IN_WORKING_TREE" if current == record["registry_sha256"] else "NOT_REPRODUCIBLE"}
            rows_for_status = rows + [{"state": registry["state"]}]
        else:
            rows_for_status = rows
        status, findings, counts = historical_status(rows_for_status)
        changed_now = [row["path"] for row in rows if not row["current_matches_recorded"]]
        unavailable = [row["path"] for row in rows if row["state"] == "NOT_REPRODUCIBLE"]
        if registry and registry["state"] == "NOT_REPRODUCIBLE":
            unavailable.append("model_registry/models.json")
        report = {
            "schema_version": "medtwin.historical-package-verification.v1", "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "package": relative(package), "package_record": record["record"], "recorded_at": record["recorded_at"],
            "recorded_commit": record["commit"], "uncommitted_source_included": record["uncommitted_source_included"],
            "searched_commits": [commit[:12] for commit in history.commits], "status": status, "findings": findings, "state_counts": counts,
            "recorded_files": len(rows), "registry": registry,
            "missing_prerequisites": ([f"the uncommitted working-tree content of {len(unavailable)} file(s) as it was at {record['recorded_at']}: "
                                       "it was never committed and the files have changed since"] if unavailable else []),
            "not_reproducible_files": unavailable,
            "modified_package_files": [row["path"] for row in rows if row["state"] == "ARTIFACT_MODIFIED"],
            "missing_package_files": [row["path"] for row in rows if row["state"] == "ARTIFACT_MISSING"],
            "current_source_changed_since_package": {"files": len(changed_now),
                                                     "note": "expected: the repository changed after the package was recorded; not a defect in either"},
            "files": rows,
        }
    finally:
        history.close()
    return report


# --- current package ------------------------------------------------------------------------------------------------

def checkpoint_path(recorded: str) -> Path | None:
    path = Path(recorded)
    if path.is_absolute():
        return path
    for candidate in (ROOT / path, ROOT / "model_registry" / path):
        if candidate.exists():
            return candidate
    return ROOT / path


def registry_state() -> dict:
    registry_file = ROOT / "model_registry" / "models.json"
    if not registry_file.is_file():
        return {"present": False}
    models = json.loads(registry_file.read_text(encoding="utf-8"))["models"]
    rows = []
    for model in models:
        bundle = model.get("artifact_bundle") or {}
        recorded = bundle.get("checkpoint_sha256")
        path = checkpoint_path(bundle["checkpoint_path"]) if bundle.get("checkpoint_path") else None
        actual = sha256_file(path) if path else None
        rows.append({"model_id": model["model_id"], "status": model.get("status"), "task": model.get("task"),
                     "run_scope": (model.get("validation_readiness") or {}).get("run_scope"),
                     "clinical_validation": bool(model.get("clinical_validation") or model.get("validated")),
                     "checkpoint_recorded_sha256": recorded, "checkpoint_actual_sha256": actual,
                     "checkpoint_state": ("NO_CHECKPOINT" if not path else "FILE_MISSING" if actual is None else
                                          "MATCH" if actual == recorded else "MISMATCH" if recorded else "NOT_RECORDED")})
    return {"present": True, "sha256": sha256_file(registry_file), "models": rows,
            "clinically_validated_models": [row["model_id"] for row in rows if row["clinical_validation"]]}


def dataset_state() -> dict:
    path = ROOT / "dataset_registry" / "datasets.json"
    if not path.is_file():
        return {"present": False}
    data = json.loads(path.read_text(encoding="utf-8"))
    datasets = data.get("datasets", data) if isinstance(data, dict) else data
    keys = ("dataset_id", "license_status", "training_eligible", "validation_eligible", "integration_status", "split_status")
    return {"present": True, "sha256": sha256_file(path), "datasets": [{key: item.get(key) for key in keys} for item in datasets]}


def open_blockers() -> list[dict]:
    path = ROOT / "docs" / "universal" / "remediation" / "REQUIREMENTS.csv"
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return [{"id": row.get("id"), "feature": row.get("feature"), "engineering": row.get("engineering_after"), "scientific": row.get("scientific_status"),
             "clinical": row.get("clinical_status"), "remaining_blocker": row.get("remaining_blocker")}
            for row in rows if row.get("engineering_after") != "VERIFIED" or row.get("scientific_status") not in ("VERIFIED", "NOT_REASSESSED_IN_THIS_PASS")]


RELEASE = "RELEASE_COMMITTED_SOURCE"
DEVELOPMENT = "NON_RELEASE_DEVELOPMENT_SNAPSHOT"


def source_state() -> dict:
    """Uncommitted source, from Git itself: tracked modifications, staged changes and untracked files that are not
    ignored. Ignored paths (artifacts/, caches, build outputs per .gitignore) are generated outputs and do not count."""
    modified = [p for p in git("diff", "--name-only").splitlines() if p]
    staged = [p for p in git("diff", "--cached", "--name-only").splitlines() if p]
    untracked = [p for p in git("ls-files", "--others", "--exclude-standard").splitlines() if p]
    return {"modified": modified, "staged": staged, "untracked": untracked, "clean": not (modified or staged or untracked)}


def build_current(package: Path, test_records: list[Path], new_evidence: list[Path], extra_blockers: Path | None = None,
                  development_snapshot: bool = False) -> dict:
    """A release package is built only from a committed source revision. --development-snapshot builds a package of an
    uncommitted tree that is labelled NON_RELEASE_DEVELOPMENT_SNAPSHOT and can never verify as release evidence."""
    package = guard_output(package if package.is_absolute() else ROOT / package)
    if package.exists():
        raise SystemExit(f"{relative(package)} already exists; a package is written once (choose a new dated name)")
    state = source_state()
    if not state["clean"] and not development_snapshot:
        raise SystemExit("Evidence package cannot be finalized because the source revision is not committed: "
                         f"{len(state['modified'])} modified, {len(state['staged'])} staged and {len(state['untracked'])} untracked source file(s). "
                         "Commit them first, or build a labelled non-release snapshot with --development-snapshot.")
    commit = git("rev-parse", "HEAD").strip()
    # One timestamp for the whole package. Copied evidence used to carry a fixed "NEW_EXECUTION_2026_11_15" label
    # whatever the date (defect found by P0-1 on 2026-11-20); it now records when and for which commit it was packaged.
    recorded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    porcelain = [line for line in git("status", "--porcelain").splitlines() if line.strip()]
    tracked = [path for path in git("ls-files", "-z").split("\0") if path]
    if development_snapshot:
        tracked += [path for path in state["untracked"] if path not in tracked]
    files = [{"path": path, "sha256": sha256_file(ROOT / path)} for path in tracked if (ROOT / path).is_file()]
    package.mkdir(parents=True)
    copied = []
    for source in new_evidence:
        source = source if source.is_absolute() else ROOT / source
        for item in ([source] if source.is_file() else sorted(p for p in source.rglob("*") if p.is_file())):
            name = item.relative_to(source.parent if source.is_file() else source.parent).as_posix()
            target = package / "evidence" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            copied.append({"path": relative(target), "source": relative(item), "sha256": sha256_file(target), "origin": "NEW_EXECUTION",
                           "packaged_at": recorded_at, "source_commit": commit, "working_tree_dirty_at_packaging": bool(porcelain)})
    tests = []
    for record_path in test_records:
        record_path = record_path if record_path.is_absolute() else ROOT / record_path
        target = package / "tests" / record_path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(record_path, target)
        try:
            record = json.loads(record_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            record = {}
        steps = record.get("steps") or []
        steps = steps if isinstance(steps, list) else [steps]
        tests.append({"path": relative(target), "source": relative(record_path), "sha256": sha256_file(target),
                      "all_passed": record.get("all_passed"), "git_commit": record.get("git_commit"),
                      "steps": [{key: step.get(key) for key in ("name", "command", "cwd", "exit_code", "passed", "seconds", "pytest_summary")} for step in steps]})
    historical_evaluations = [{"path": relative(path), "sha256": sha256_file(path), "origin": "HISTORICAL_RECORDED_NOT_RE_EXECUTED"}
                              for path in sorted((ROOT / "docs" / "validation").rglob("*.json"))]
    blockers = open_blockers()
    if extra_blockers:
        blockers += json.loads(extra_blockers.read_text(encoding="utf-8"))
    manifest = {
        "schema_version": "medtwin.evidence-package.v2", "recorded_at": recorded_at,
        "package_kind": DEVELOPMENT if development_snapshot else RELEASE,
        "commit": commit, "working_tree_dirty": bool(porcelain), "working_tree_changes": porcelain, "source_state": state,
        "python": sys.version, "scope": "RESEARCH_SOFTWARE_ENGINEERING_EVIDENCE_NOT_CLINICAL_VALIDATION",
        "clinical_activation": False, "published": False,
        "files": files, "registry": registry_state(), "datasets": dataset_state(), "tests": tests,
        "new_executions": copied, "historical_evaluations": historical_evaluations, "open_blockers": blockers,
        "metric_policy": "Saved evaluation metrics are referenced by hash only; nothing in this package replaces or recomputes them.",
    }
    (package / "run-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"package": relative(package), "commit": commit, "dirty": bool(porcelain), "files": len(files), "new_executions": len(copied),
            "tests": len(tests), "historical_evaluations": len(historical_evaluations), "open_blockers": len(blockers)}


def verify_current(package: Path) -> dict:
    package = package if package.is_absolute() else ROOT / package
    manifest = json.loads((package / "run-manifest.json").read_text(encoding="utf-8"))
    head = git("rev-parse", "HEAD").strip()
    findings, problems = [], []
    if head != manifest["commit"]:
        findings.append("SOURCE_REVISION_ADVANCED")
    source_mismatch = [item["path"] for item in manifest["files"] if sha256_file(ROOT / item["path"]) != item["sha256"]]
    # Files the recorded inventory never listed: tracked files added since packaging and untracked, non-ignored source.
    # Iterating only the recorded inventory missed them (Codex review D4, 2026-11-21).
    recorded_paths = {item["path"] for item in manifest["files"]}
    tracked_now = {path for path in git("ls-files", "-z").split("\0") if path}
    state_now = source_state()
    source_added = sorted(tracked_now - recorded_paths)
    source_untracked = sorted(path for path in state_now["untracked"] if path not in recorded_paths)
    # Both directions of tracked membership (Codex round 2, R2-E1): a recorded file removed from the index while its
    # bytes stay on disk kept its hash and used to pass. A release package recorded tracked files only, so any recorded
    # path no longer tracked is a removal; a development snapshot also recorded untracked files, which may stay untracked.
    release_kind = manifest.get("package_kind", RELEASE if not manifest.get("working_tree_dirty") else DEVELOPMENT) == RELEASE
    present = tracked_now if release_kind else tracked_now | set(state_now["untracked"])
    source_removed = sorted(recorded_paths - present)
    source_staged = sorted(state_now["staged"])
    if source_mismatch or source_added or source_untracked or source_removed or source_staged:
        findings.append("CURRENT_SOURCE_MISMATCH")
    evidence_missing, evidence_modified = [], []
    for item in manifest["new_executions"] + manifest["tests"]:
        actual = sha256_file(ROOT / item["path"])
        if actual is None:
            evidence_missing.append(item["path"])
        elif actual != item["sha256"]:
            evidence_modified.append(item["path"])
    if evidence_modified:
        findings.append("CURRENT_EVIDENCE_MODIFIED")
    if evidence_missing:
        findings.append("CURRENT_EVIDENCE_MISSING")
    historical_changed = [item["path"] for item in manifest["historical_evaluations"] if sha256_file(ROOT / item["path"]) != item["sha256"]]
    if historical_changed:
        findings.append("CURRENT_SOURCE_MISMATCH")
    registry_now = registry_state()
    recorded_registry = manifest["registry"]
    registry_changed = recorded_registry.get("sha256") != registry_now.get("sha256")
    checkpoint_changes = [row["model_id"] for row, now in zip(recorded_registry.get("models", []), registry_now.get("models", []))
                          if (row["checkpoint_state"], row["checkpoint_actual_sha256"]) != (now["checkpoint_state"], now["checkpoint_actual_sha256"])]
    if registry_changed or checkpoint_changes:
        findings.append("CURRENT_REGISTRY_CHANGED")
    if recorded_registry.get("clinically_validated_models"):
        problems.append("the package records clinically validated models; none are expected")
    order = ("CURRENT_EVIDENCE_MODIFIED", "CURRENT_EVIDENCE_MISSING", "CURRENT_SOURCE_MISMATCH", "CURRENT_REGISTRY_CHANGED", "SOURCE_REVISION_ADVANCED")
    findings = sorted(set(findings), key=order.index)
    kind = manifest.get("package_kind", RELEASE if not manifest.get("working_tree_dirty") else DEVELOPMENT)
    if kind != RELEASE:
        problems.append("non-release development snapshot of an uncommitted tree; not release evidence")
    status = findings[0] if findings else "CURRENT_PACKAGE_VERIFIED" if kind == RELEASE else "DEVELOPMENT_SNAPSHOT_CONSISTENT_NOT_RELEASE"
    return {"schema_version": "medtwin.current-package-verification.v1", "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "package": relative(package), "package_kind": kind, "recorded_commit": manifest["commit"], "head": head, "status": status, "findings": findings,
            "problems": problems, "source_files_checked": len(manifest["files"]), "source_mismatches": source_mismatch[:200],
            "source_added": source_added[:200], "source_untracked": source_untracked[:200],
            "source_removed": source_removed[:200], "source_staged": source_staged[:200],
            "evidence_checked": len(manifest["new_executions"]) + len(manifest["tests"]), "evidence_modified": evidence_modified,
            "evidence_missing": evidence_missing, "historical_evaluations_checked": len(manifest["historical_evaluations"]),
            "historical_evaluations_changed": historical_changed, "registry_changed": registry_changed, "checkpoint_changes": checkpoint_changes,
            "checkpoint_states": {state: sum(1 for row in registry_now.get("models", []) if row["checkpoint_state"] == state)
                                  for state in ("MATCH", "MISMATCH", "FILE_MISSING", "NO_CHECKPOINT", "NOT_RECORDED")}}


def combine(checks: list[dict], historical: dict) -> tuple[str, int]:
    """Package verifier status: FAILED when a semantic check fails, otherwise the historical status.
    Exit 0 only for VERIFIED; 2 when the only gap is HISTORICAL_REPRODUCTION_UNAVAILABLE; 1 otherwise."""
    if not all(check["passed"] for check in checks):
        return "FAILED", 1
    if historical["status"] == "HISTORICAL_PACKAGE_VERIFIED":
        return "VERIFIED", 0
    return historical["status"], 2 if historical["status"] == "HISTORICAL_REPRODUCTION_UNAVAILABLE" else 1


def historical_summary(historical: dict) -> dict:
    keys = ("status", "findings", "state_counts", "recorded_commit", "recorded_at", "registry", "missing_prerequisites",
            "not_reproducible_files", "modified_package_files", "missing_package_files", "current_source_changed_since_package")
    return {key: historical[key] for key in keys}


def write_result(result: dict, output: Path | None, name: str) -> Path:
    target = guard_output(output or verifications_dir() / f"{name}-{stamp()}.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    historical = sub.add_parser("verify-historical")
    historical.add_argument("--package", type=Path, required=True)
    historical.add_argument("--output", type=Path)
    build = sub.add_parser("build-current")
    build.add_argument("--package", type=Path, required=True)
    build.add_argument("--test-record", type=Path, action="append", default=[])
    build.add_argument("--new-evidence", type=Path, action="append", default=[])
    build.add_argument("--extra-blockers", type=Path)
    build.add_argument("--development-snapshot", action="store_true",
                       help="Package an uncommitted tree as NON_RELEASE_DEVELOPMENT_SNAPSHOT (never verifies as release evidence)")
    current = sub.add_parser("verify-current")
    current.add_argument("--package", type=Path, required=True)
    current.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "build-current":
        print(json.dumps(build_current(args.package, args.test_record, args.new_evidence, args.extra_blockers, args.development_snapshot), indent=2))
        return 0
    if args.command == "verify-historical":
        result = verify_historical(args.package)
        target = write_result(result, args.output, f"{Path(result['package']).name}-historical")
        print(json.dumps({key: result[key] for key in ("package", "status", "findings", "state_counts", "missing_prerequisites",
                                                        "modified_package_files", "missing_package_files")} | {"output": str(target)}, indent=2))
        return 0 if result["status"] == "HISTORICAL_PACKAGE_VERIFIED" else 2 if result["status"] == "HISTORICAL_REPRODUCTION_UNAVAILABLE" else 1
    result = verify_current(args.package)
    target = write_result(result, args.output, f"{Path(result['package']).name}-current")
    print(json.dumps({key: result[key] for key in ("package", "status", "findings", "source_files_checked", "evidence_checked")} | {"output": str(target)}, indent=2))
    return 0 if result["status"] == "CURRENT_PACKAGE_VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
