"""Private-validation gate: list every skipped test in pytest junit XML files and block on any skip it does not permit.

Public CI skips tests whose private artifacts (checkpoints, OOD references, cohorts, derived meshes) stay out of the
repository. A private validation run must not: it runs on the host that holds them, so a skip there means a mandatory
artifact, dataset or dependency is missing, and model promotion must not rely on that run. This gate reads the run's
junit files, records each skip with its exact reason (the skip ledger), and exits 1 if any skip falls outside the
short list below. Each permitted skip needs an owner action that a validation run may not take on its own.

Release acceptance uses --candidate with fresh receipts from scripts.private_validation_run.
Without it, this command audits skips and failures in existing reports only.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET  # reads only junit files this host's own pytest run wrote
from pathlib import Path

# The documented entry point is `python scripts/private_validation_gate.py`; the strict-open check imports scripts.*.
_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

SUITES = {"backend": "backend/tests", "scripts": "scripts/tests"}
COMMIT = re.compile(r"[0-9a-f]{40}")

PERMITTED = {
    "test_clinical_nlp_adapter::test_real_medspacy_without_unverified_medcat_in_wsl": (
        "OWNER_OPT_IN", "set MEDTWIN_TEST_WSL=1 to run medSpaCy in WSL without unverified MedCAT"
    ),
    "test_scispacy_adapter::test_real_scispacy_in_wsl_negates_a_denied_disease": (
        "OWNER_OPT_IN", "set MEDTWIN_TEST_WSL=1 to run scispaCy in WSL"
    ),
    "test_radgraph_adapter::test_real_radgraph_on_the_demo_ct_report": (
        "OWNER_OPT_IN", "set MEDTWIN_TEST_RADGRAPH=1 to run the RadGraph-XL model"
    ),
    "test_managed_upload_reads::test_symbolic_link_is_refused_even_when_it_points_inside": (
        "HOST_PRIVILEGE_SYMLINK", "this account cannot create symbolic links"
    ),
    "test_managed_upload_reads::test_symbolic_link_escaping_the_root_is_refused": (
        "HOST_PRIVILEGE_SYMLINK", "this account cannot create symbolic links"
    ),
}


def _reason(skipped: ET.Element) -> str:
    reason = skipped.get("message") or ""
    if reason == "collection skipped":  # a module-level skip: pytest stores the (path, line, reason) tuple as text
        try:
            reason = str(ast.literal_eval(skipped.text or "")[2])
        except (ValueError, SyntaxError, IndexError, TypeError):
            reason = skipped.text or ""
    return reason.removeprefix("Skipped: ")


def read(junit: Path) -> tuple[dict, list[dict]]:
    raw = junit.read_bytes()
    root = ET.fromstring(raw)
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite") if root.tag == "testsuites" else []
    if not suites:
        raise ValueError("no JUnit test suites")
    totals = dict.fromkeys(("tests", "failures", "errors", "skipped"), 0)
    cases = []
    for suite in suites:
        suite_cases = suite.findall("testcase")
        counts = {key: int(suite.get(key, "-1")) for key in totals}
        if min(counts.values()) < 0 or counts["tests"] < len(suite_cases):
            raise ValueError("invalid JUnit suite totals")
        for key, tag in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped")):
            if counts[key] != sum(len(case.findall(tag)) for case in suite_cases):
                raise ValueError(f"JUnit {key} total disagrees with testcase results")
        for key, count in counts.items():
            totals[key] += count
        cases.extend(suite_cases)
    executed_cases = sum(case.find("skipped") is None for case in cases)
    summary = {"file": junit.name, "sha256": hashlib.sha256(raw).hexdigest(), "testcases": len(cases),
               "executed_cases": executed_cases, **totals}
    rows = []
    for case in cases:
        for skipped in case.findall("skipped"):
            reason = _reason(skipped)
            module = case.get("classname", "")
            name = case.get("name", "")
            test = "::".join(filter(None, (module, name)))
            key = f"{module.rsplit('.', 1)[-1]}::{name}"
            permitted, expected = PERMITTED.get(key, ("BLOCKING", ""))
            category = permitted if reason == expected else "BLOCKING"
            rows.append({"suite": junit.name, "test": test, "type": skipped.get("type", ""), "reason": reason,
                         "category": category})
    return summary, rows


def candidate_suite(path: Path, summary: dict, candidate: str) -> str:
    receipt = json.loads(path.with_suffix(".receipt.json").read_text(encoding="utf-8"))
    if not isinstance(receipt, dict):
        raise ValueError("invalid private suite receipt")
    suite = receipt.get("suite")
    if not isinstance(suite, str) or suite not in SUITES or receipt.get("target") != SUITES[suite]:
        raise ValueError("private suite receipt does not cover a required suite")
    if receipt.get("candidate") != candidate or receipt.get("junit_sha256") != summary["sha256"]:
        raise ValueError("private suite receipt does not match the candidate and JUnit file")
    if (any(type(receipt.get(key)) is not int for key in ("exit_code", "deselected", "collected"))
            or receipt["exit_code"] != 0 or receipt["deselected"] != 0
            or receipt["collected"] != summary["testcases"]):
        raise ValueError("private suite did not finish the entire collection successfully")
    if receipt.get("private_artifacts_required") is not True or (suite == "backend" and receipt.get("postgres_verified") is not True):
        raise ValueError("private suite prerequisites were not verified")
    return suite


def gate(paths: list[Path], *, candidate: str | None = None) -> dict:
    summaries, skips, invalid = [], [], []
    verified_suites = set()
    if candidate is not None and not COMMIT.fullmatch(candidate):
        invalid.append({"file": "candidate", "reason": "a full Git commit SHA is required"})
    for path in paths:
        try:
            summary, rows = read(path)
        except (OSError, ET.ParseError, ValueError) as exc:
            invalid.append({"file": path.name, "reason": str(exc)})
            continue
        summaries.append(summary)
        skips.extend(rows)
        if not summary["executed_cases"]:
            invalid.append({"file": path.name, "reason": "no executed testcases in JUnit report"})
        if candidate is not None:
            try:
                suite = candidate_suite(path, summary, candidate)
                if suite in verified_suites:
                    raise ValueError(f"duplicate private suite receipt: {suite}")
                verified_suites.add(suite)
            except (OSError, ValueError) as exc:
                invalid.append({"file": path.name, "reason": str(exc)})
    if candidate is not None:
        for suite in sorted(SUITES.keys() - verified_suites):
            invalid.append({"file": suite, "reason": "missing complete private suite receipt"})
    blocking = [row for row in skips if row["category"] == "BLOCKING"]
    failing = sum(s["failures"] + s["errors"] for s in summaries)
    return {"junit": summaries, "skips": skips, "blocking_skips": len(blocking), "permitted_skips": len(skips) - len(blocking),
            "failures_and_errors": failing,
            "candidate": candidate, "scope": "CANDIDATE_ACCEPTANCE" if candidate is not None else "SKIP_AUDIT",
            "verified_suites": sorted(verified_suites), "invalid_reports": invalid,
            "verdict": "PASS" if summaries and not (invalid or blocking or failing) else "BLOCKED",
            "permitted_skips_by_test": {test: {"category": category, "reason": reason}
                                        for test, (category, reason) in PERMITTED.items()}}


def strict_open_findings(root: Path, candidate: str) -> list[str]:
    """Check the same clean candidate identified by the private test receipts."""
    try:
        from scripts.open_resource_audit import build_audit

        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=root, text=True)
        if head != candidate or status:
            return ["OPEN_RESOURCE_CHECKOUT_NOT_CLEAN_CANDIDATE"]
        return build_audit(root)["release_errors"]
    except (ImportError, OSError, subprocess.CalledProcessError, TypeError, ValueError, KeyError):
        return ["OPEN_RESOURCE_AUDIT_UNAVAILABLE"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("junit", nargs="+", type=Path)
    parser.add_argument("--candidate", help="require complete backend and scripts receipts for this Git commit")
    parser.add_argument("--strict-open-root", type=Path, help="also check the strict open policy in this clean candidate checkout")
    parser.add_argument("--output", type=Path, help="write the ledger as JSON (never overwrites)")
    args = parser.parse_args(argv)
    if args.strict_open_root is not None and (args.candidate is None or not COMMIT.fullmatch(args.candidate)):
        parser.error("--strict-open-root requires a full --candidate SHA")
    result = gate(args.junit, candidate=args.candidate)
    if args.strict_open_root is not None:
        result["scope"] = "STRICT_OPEN_CANDIDATE_ACCEPTANCE"
        findings = strict_open_findings(args.strict_open_root, args.candidate)
        result["open_resource_findings"] = findings
        if findings:
            result["verdict"] = "BLOCKED"
        for finding in findings:
            print(f"STRICT_OPEN {finding}")
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
            handle.write("\n")
    for row in result["skips"]:
        print(f"{row['category']:24} {row['test']}  --  {row['reason']}")
    for s in result["junit"]:
        print(f"{s['file']}: tests {s['tests']}, failures {s['failures']}, errors {s['errors']}, skipped {s['skipped']}")
    for report in result["invalid_reports"]:
        print(f"INVALID_REPORT {report['file']}: {report['reason']}")
    title = "PRIVATE VALIDATION" if args.candidate is not None else "PRIVATE SKIP AUDIT"
    print(f"{title} {result['verdict']}: {result['blocking_skips']} blocking skips, "
          f"{result['permitted_skips']} permitted, {result['failures_and_errors']} failures and errors")
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
