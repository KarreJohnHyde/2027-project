"""Regression tests for scripts/verify.ps1 and scripts/test_results_report.py (2026-11-15 remediation).

The 2026-11-15 report run found verify.ps1 starting pytest inside backend/, where two test modules could not import
ml_training and collection stopped. These tests start the harness from an unrelated working directory and check that
it runs from the repository root, imports both backend/ and root packages, records real counts, reports a failing
step as failed, and that a failed run never replaces the committed test-results document.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROBES = "scripts/tests/harness_probes"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(os.name != "nt" or POWERSHELL is None or not (ROOT / ".venv" / "Scripts" / "python.exe").is_file(),
                                reason="verify.ps1 is the Windows harness and needs the project .venv")


def run_harness(tmp_path: Path, target: str) -> tuple[subprocess.CompletedProcess, dict]:
    out = tmp_path / "records"
    elsewhere = tmp_path / "started-here"
    elsewhere.mkdir()
    completed = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "verify.ps1"),
                                "-Steps", "backend-pytest", "-PytestTargets", target, "-OutDir", str(out)],
                               cwd=elsewhere, capture_output=True, text=True, timeout=600)
    records = sorted(out.glob("*.json"))
    assert len(records) == 1, completed.stdout + completed.stderr
    return completed, json.loads(records[0].read_text(encoding="utf-8-sig"))


def test_harness_runs_pytest_from_the_repository_root_when_started_elsewhere(tmp_path):
    completed, record = run_harness(tmp_path, f"{PROBES}/probe_import_context.py")
    step = record["steps"][0] if isinstance(record["steps"], list) else record["steps"]
    assert completed.returncode == 0, completed.stdout[-3000:]
    assert Path(record["repository_root"]) == ROOT and Path(step["cwd"]) == ROOT
    assert Path(record["invoked_from"]) == tmp_path / "started-here"
    assert step["passed"] is True and step["exit_code"] == 0
    assert step["pytest_counts"]["passed"] == 1 and step["pytest_counts"]["failed"] == 0 and step["pytest_counts"]["errors"] == 0
    assert record["all_passed"] is True and Path(step["log"]).is_file()


def test_harness_hides_the_gpu_from_the_regression_suite(tmp_path, monkeypatch):
    """Serving picks CUDA whenever it is visible, so CPU assertions failed when a GPU was present (11 December 2026)."""
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    completed, record = run_harness(tmp_path, f"{PROBES}/probe_cpu_only.py")
    step = record["steps"][0] if isinstance(record["steps"], list) else record["steps"]
    assert completed.returncode == 0, completed.stdout[-3000:]
    assert step["pytest_counts"]["passed"] == 1

def test_a_failing_synthetic_step_is_reported_as_failure(tmp_path):
    completed, record = run_harness(tmp_path, f"{PROBES}/probe_synthetic_failure.py")
    step = record["steps"][0] if isinstance(record["steps"], list) else record["steps"]
    assert completed.returncode == 1
    assert step["passed"] is False and step["exit_code"] != 0
    assert step["pytest_counts"]["failed"] == 1 and "1 failed" in step["pytest_summary"]
    assert record["all_passed"] is False


def test_unknown_step_fails_closed_and_still_writes_a_record(tmp_path):
    out = tmp_path / "records"
    completed = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "verify.ps1"),
                                "-Steps", "no-such-step", "-OutDir", str(out)], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    record = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8-sig"))
    assert completed.returncode == 1 and record["all_passed"] is False and "unknown step" in record["fatal_error"]


def test_pytest_from_the_backend_directory_imports_repository_root_packages():
    """The original failure mode: pytest started inside backend/ (pytest.ini now adds the repository root)."""
    completed = subprocess.run([sys.executable, "-m", "pytest", str(ROOT / PROBES / "probe_import_context.py"), "-q", "-p", "no:cacheprovider"],
                               cwd=ROOT / "backend", capture_output=True, text=True, timeout=300)
    assert completed.returncode == 0, completed.stdout[-3000:]


def write_record(tmp_path: Path, all_passed: bool, summary: str) -> Path:
    step = {"name": "backend-pytest", "command": "python -m pytest", "cwd": str(ROOT), "exit_code": 0 if all_passed else 1,
            "passed": all_passed, "seconds": 1.0, "output_tail": summary, "pytest_summary": summary}
    record = {"run_at": "2026-11-15T00:00:00Z", "git_commit": "0" * 40, "working_tree_dirty": False, "steps": [step], "all_passed": all_passed}
    path = tmp_path / "20261115T000000Z.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def test_a_failed_run_never_replaces_the_committed_results_document(tmp_path):
    committed = ROOT / "docs" / "testing" / "EXECUTED_TEST_RESULTS.md"
    before = committed.read_bytes()
    record = write_record(tmp_path, False, "3 failed, 1171 passed, 5 skipped in 10.00s")
    completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "test_results_report.py"), str(record)], cwd=tmp_path,
                               capture_output=True, text=True, timeout=120)
    assert completed.returncode == 0, completed.stderr
    assert committed.read_bytes() == before
    written = record.with_suffix(".md").read_text(encoding="utf-8")
    assert "FAILURES PRESENT" in written and "3 failed, 1171 passed, 5 skipped" in written


def test_an_explicit_output_path_receives_a_passing_report(tmp_path):
    record = write_record(tmp_path, True, "12 passed in 1.00s")
    target = tmp_path / "out.md"
    completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "test_results_report.py"), str(record), "--output", str(target)],
                               capture_output=True, text=True, timeout=120)
    assert completed.returncode == 0, completed.stderr
    assert "ALL PASSED" in target.read_text(encoding="utf-8") and "12 passed" in target.read_text(encoding="utf-8")
