"""Version-aware evidence-package verification (scripts/evidence_packages.py, 2026-11-15 remediation).

Each test builds a throwaway Git repository so historical mismatch, missing evidence, tampering, unreproducible
source and current-package integrity are shown to be reported distinctly. No project file is touched.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import evidence_packages as ep  # noqa: E402


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.email=qa@example.invalid", "-c", "user.name=qa", "-c", "core.autocrlf=false", *args],
                          capture_output=True, text=True, check=True).stdout


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    (root / ".gitignore").write_text("artifacts/\n", encoding="utf-8")
    (root / "app.py").write_bytes(b"VERSION = 1\n")
    (root / "model_registry").mkdir()
    (root / "model_registry" / "models.json").write_text(json.dumps({"models": []}), encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    monkeypatch.setattr(ep, "ROOT", root)
    return root


def historical_package(root: Path, files: dict[str, bytes], artifacts: dict[str, bytes]) -> Path:
    package = root / "artifacts" / "pkg-2026-11-01"
    package.mkdir(parents=True)
    for name, data in artifacts.items():
        (package / name).write_bytes(data)
    recorded = {path: sha(data) for path, data in files.items()}
    recorded |= {f"artifacts/pkg-2026-11-01/{name}": sha(data) for name, data in artifacts.items()}
    commit = git(root, "rev-parse", "HEAD").strip()
    manifest = {"commit": commit, "recorded_at": "2026-11-01T00:00:00+00:00", "files": [{"path": p, "sha256": s} for p, s in recorded.items()],
                "registry_sha256_preserved": None}
    (package / "run-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return package


def test_a_repository_that_moved_on_is_not_a_broken_historical_package(repo):
    package = historical_package(repo, {"app.py": b"VERSION = 1\n"}, {"proof.json": b"{}"})
    (repo / "app.py").write_bytes(b"VERSION = 2\n")
    git(repo, "commit", "-q", "-am", "later change")
    result = ep.verify_historical(package)
    assert result["status"] == "HISTORICAL_PACKAGE_VERIFIED"
    assert result["current_source_changed_since_package"]["files"] == 1
    row = next(r for r in result["files"] if r["path"] == "app.py")
    assert row["state"] == "REPRODUCED_AT_COMMIT" and not row["current_matches_recorded"]


def test_missing_package_evidence_is_reported_as_missing(repo):
    package = historical_package(repo, {"app.py": b"VERSION = 1\n"}, {"proof.json": b"{}"})
    (package / "proof.json").unlink()
    result = ep.verify_historical(package)
    assert result["status"] == "HISTORICAL_EVIDENCE_MISSING" and result["missing_package_files"] == ["artifacts/pkg-2026-11-01/proof.json"]


def test_tampered_package_evidence_is_reported_as_modified(repo):
    package = historical_package(repo, {"app.py": b"VERSION = 1\n"}, {"proof.json": b'{"passed": false}'})
    (package / "proof.json").write_bytes(b'{"passed": true}')
    result = ep.verify_historical(package)
    assert result["status"] == "HISTORICAL_EVIDENCE_MODIFIED" and result["modified_package_files"] == ["artifacts/pkg-2026-11-01/proof.json"]


def test_never_committed_source_is_reproduction_unavailable_with_its_prerequisite(repo):
    package = historical_package(repo, {"app.py": b"VERSION = 1.5  # uncommitted when recorded\n"}, {"proof.json": b"{}"})
    result = ep.verify_historical(package)
    assert result["status"] == "HISTORICAL_REPRODUCTION_UNAVAILABLE"
    assert result["not_reproducible_files"] == ["app.py"] and "never committed" in result["missing_prerequisites"][0]


def test_crlf_and_lf_forms_of_committed_content_both_reproduce(repo):
    package = historical_package(repo, {"app.py": b"VERSION = 1\r\n"}, {})
    assert ep.verify_historical(package)["files"][0]["state"] == "REPRODUCED_AT_COMMIT"


def test_package_verifier_status_combines_semantic_and_historical_results():
    passed = [{"name": "x", "passed": True}]
    assert ep.combine(passed, {"status": "HISTORICAL_PACKAGE_VERIFIED"}) == ("VERIFIED", 0)
    assert ep.combine(passed, {"status": "HISTORICAL_REPRODUCTION_UNAVAILABLE"}) == ("HISTORICAL_REPRODUCTION_UNAVAILABLE", 2)
    assert ep.combine(passed, {"status": "HISTORICAL_EVIDENCE_MODIFIED"}) == ("HISTORICAL_EVIDENCE_MODIFIED", 1)
    assert ep.combine([{"name": "x", "passed": False}], {"status": "HISTORICAL_PACKAGE_VERIFIED"}) == ("FAILED", 1)


def test_current_package_verifies_then_detects_source_and_evidence_changes(repo, tmp_path):
    evidence = repo / "artifacts" / "run" / "outputs"
    evidence.mkdir(parents=True)
    (evidence / "report.json").write_text('{"status": "PASS"}', encoding="utf-8")
    built = ep.build_current(repo / "artifacts" / "evidence-2026-11-15", [], [evidence])
    assert built["files"] == 3 and built["new_executions"] == 1 and built["dirty"] is False
    package = repo / "artifacts" / "evidence-2026-11-15"
    assert ep.verify_current(package)["status"] == "CURRENT_PACKAGE_VERIFIED"
    copied = next(package.rglob("report.json"))
    copied.write_text('{"status": "FAIL"}', encoding="utf-8")
    assert ep.verify_current(package)["status"] == "CURRENT_EVIDENCE_MODIFIED"
    copied.write_text('{"status": "PASS"}', encoding="utf-8")
    (repo / "app.py").write_bytes(b"VERSION = 3\n")
    result = ep.verify_current(package)
    assert result["status"] == "CURRENT_SOURCE_MISMATCH" and result["source_mismatches"] == ["app.py"]


def test_source_added_after_packaging_is_a_mismatch_committed_or_not(repo):
    """Regression (Codex review D4): verify-current only re-hashed the recorded inventory, so a new file passed."""
    ep.build_current(repo / "artifacts" / "evidence-inventory", [], [])
    package = repo / "artifacts" / "evidence-inventory"
    assert ep.verify_current(package)["status"] == "CURRENT_PACKAGE_VERIFIED"
    (repo / "added.py").write_bytes(b"NEW = True\n")
    untracked = ep.verify_current(package)
    assert untracked["status"] == "CURRENT_SOURCE_MISMATCH" and untracked["source_untracked"] == ["added.py"]
    git(repo, "add", "added.py")
    git(repo, "commit", "-q", "-m", "add a file")
    committed = ep.verify_current(package)
    assert committed["findings"] == ["CURRENT_SOURCE_MISMATCH", "SOURCE_REVISION_ADVANCED"]
    assert committed["source_added"] == ["added.py"] and committed["source_mismatches"] == []


def test_a_recorded_file_removed_from_the_index_is_a_mismatch_even_with_its_bytes_kept(repo):
    """Regression (Codex round 2, R2-E1): `git rm --cached` kept the file's bytes, so its hash matched and it passed."""
    ep.build_current(repo / "artifacts" / "evidence-membership", [], [])
    package = repo / "artifacts" / "evidence-membership"
    git(repo, "rm", "-q", "--cached", "app.py")  # staged deletion; app.py stays on disk, now untracked
    result = ep.verify_current(package)
    assert result["status"] == "CURRENT_SOURCE_MISMATCH"
    assert result["source_removed"] == ["app.py"] and result["source_staged"] == ["app.py"] and result["source_mismatches"] == []
    git(repo, "reset", "-q", "HEAD", "--", "app.py")  # back in the index: the package verifies again
    assert ep.verify_current(package)["status"] == "CURRENT_PACKAGE_VERIFIED"


def test_copied_evidence_records_its_own_packaging_time_and_commit(repo, monkeypatch):
    """Regression (P0-1, 2026-11-20): copied evidence was labelled NEW_EXECUTION_2026_11_15 whatever the date."""
    class FixedClock:
        @staticmethod
        def now(tz=None):
            from datetime import datetime as real
            return real(2031, 2, 3, 4, 5, 6, tzinfo=tz)
    monkeypatch.setattr(ep, "datetime", FixedClock)
    evidence = repo / "artifacts" / "run" / "outputs"
    evidence.mkdir(parents=True)
    (evidence / "report.json").write_text('{"status": "PASS"}', encoding="utf-8")
    ep.build_current(repo / "artifacts" / "evidence-dated", [], [evidence])
    manifest = json.loads((repo / "artifacts" / "evidence-dated" / "run-manifest.json").read_text(encoding="utf-8"))
    commit = git(repo, "rev-parse", "HEAD").strip()
    [entry] = manifest["new_executions"]
    assert entry["origin"] == "NEW_EXECUTION"
    assert entry["packaged_at"] == manifest["recorded_at"] == "2031-02-03T04:05:06+00:00"
    assert entry["source_commit"] == manifest["commit"] == commit
    assert entry["working_tree_dirty_at_packaging"] is False
    assert "2026_11_15" not in json.dumps(manifest)


@pytest.mark.parametrize("change", ["modified", "staged", "untracked"])
def test_a_release_package_is_refused_for_uncommitted_source(repo, change):
    if change == "modified":
        (repo / "app.py").write_bytes(b"VERSION = 9\n")
    elif change == "staged":
        (repo / "app.py").write_bytes(b"VERSION = 9\n")
        git(repo, "add", "app.py")
    else:
        (repo / "new_module.py").write_bytes(b"X = 1\n")
    with pytest.raises(SystemExit, match="source revision is not committed"):
        ep.build_current(repo / "artifacts" / "evidence-refused", [], [])
    assert not (repo / "artifacts" / "evidence-refused").exists()


def test_ignored_generated_outputs_do_not_block_a_release_package(repo):
    (repo / "artifacts").mkdir(exist_ok=True)
    (repo / "artifacts" / "run.log").write_text("generated", encoding="utf-8")
    built = ep.build_current(repo / "artifacts" / "evidence-clean", [], [])
    manifest = json.loads((repo / "artifacts" / "evidence-clean" / "run-manifest.json").read_text(encoding="utf-8"))
    assert built["dirty"] is False and manifest["package_kind"] == ep.RELEASE
    assert ep.verify_current(repo / "artifacts" / "evidence-clean")["status"] == "CURRENT_PACKAGE_VERIFIED"


def test_a_development_snapshot_is_labelled_and_never_verifies_as_release(repo):
    (repo / "app.py").write_bytes(b"VERSION = 9  # work in progress\n")
    ep.build_current(repo / "artifacts" / "evidence-dev", [], [], development_snapshot=True)
    manifest = json.loads((repo / "artifacts" / "evidence-dev" / "run-manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_kind"] == ep.DEVELOPMENT and manifest["source_state"]["modified"] == ["app.py"]
    result = ep.verify_current(repo / "artifacts" / "evidence-dev")
    assert result["status"] == "DEVELOPMENT_SNAPSHOT_CONSISTENT_NOT_RELEASE" and result["package_kind"] == ep.DEVELOPMENT


def test_missing_package_evidence_is_reported(repo):
    evidence = repo / "artifacts" / "run" / "outputs"
    evidence.mkdir(parents=True)
    (evidence / "report.json").write_text("{}", encoding="utf-8")
    ep.build_current(repo / "artifacts" / "evidence-missing", [], [evidence])
    next((repo / "artifacts" / "evidence-missing").rglob("report.json")).unlink()
    assert ep.verify_current(repo / "artifacts" / "evidence-missing")["status"] == "CURRENT_EVIDENCE_MISSING"


def test_current_package_is_written_once_and_never_inside_a_historical_package(repo):
    ep.build_current(repo / "artifacts" / "evidence-a", [], [])
    with pytest.raises(SystemExit):
        ep.build_current(repo / "artifacts" / "evidence-a", [], [])
    with pytest.raises(SystemExit):
        ep.build_current(repo / "artifacts" / "completion-2026-11-13" / "nested", [], [])
    with pytest.raises(SystemExit):
        ep.write_result({}, repo / "artifacts" / "review-2026-11-13" / "x.json", "x")
