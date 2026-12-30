"""Run one full private suite at a clean commit and bind its JUnit to a completion receipt."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from scripts.private_validation_gate import COMMIT, SUITES

ROOT = Path(__file__).resolve().parents[1]


class Collection:
    def __init__(self):
        self.collected = 0
        self.deselected = 0

    def pytest_collection_finish(self, session):
        self.collected = len(session.items)

    def pytest_deselected(self, items):
        self.deselected += len(items)


def verify_checkout(candidate: str) -> None:
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
    if not COMMIT.fullmatch(candidate) or head != candidate or status:
        raise ValueError("PRIVATE_VALIDATION_REQUIRES_CLEAN_CANDIDATE")


def verify_postgres() -> None:
    url, run_id, data_dir = (os.getenv(key) for key in (
        "MEDTWIN_TEST_POSTGRES_URL", "MEDTWIN_PRIVATE_PG_RUN_ID", "MEDTWIN_PRIVATE_PG_DATA_DIR"
    ))
    if not (url and run_id and data_dir):
        raise ValueError("PRIVATE_BACKEND_REQUIRES_DISPOSABLE_POSTGRES_RECEIPT")
    verifier = ROOT / "docs/implementation/postgres-portable-2026-11-28/pg_identity_check.py"
    proof = subprocess.run([sys.executable, "-I", str(verifier), run_id, data_dir],
                           env={**os.environ, "MEDTWIN_CHECK_URL": url}, capture_output=True, text=True)
    if proof.returncode or proof.stdout.strip() != "OK":
        raise ValueError("PRIVATE_BACKEND_POSTGRES_IDENTITY_MISMATCH")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--junit", required=True, type=Path)
    args = parser.parse_args(argv)
    if os.getenv("MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS") != "1" or os.getenv("PYTEST_ADDOPTS"):
        parser.error("use MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1 without injected pytest options")
    verify_checkout(args.candidate)
    junit = args.junit.resolve()
    receipt_path = junit.with_suffix(".receipt.json")
    if junit.exists() or receipt_path.exists():
        parser.error("use fresh JUnit and receipt paths")
    if args.suite == "backend":
        verify_postgres()

    # Acceptance runs on CPU, like CI and portable_postgres_run.py; set before any test imports torch.
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"

    import pytest

    collection = Collection()
    target = SUITES[args.suite]
    exit_code = int(pytest.main([str(ROOT / target), "-q", "-rs", f"--junitxml={junit}"], plugins=[collection]))
    verify_checkout(args.candidate)
    if not junit.is_file():
        return exit_code or 1
    receipt = {"candidate": args.candidate, "suite": args.suite, "target": target, "exit_code": exit_code,
               "collected": collection.collected, "deselected": collection.deselected,
               "private_artifacts_required": True, "cuda_hidden": True, "postgres_verified": args.suite == "backend",
               "junit_sha256": hashlib.sha256(junit.read_bytes()).hexdigest()}
    with receipt_path.open("x", encoding="utf-8") as handle:
        json.dump(receipt, handle, indent=2)
        handle.write("\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
