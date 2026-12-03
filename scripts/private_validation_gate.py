"""Private-validation gate: list every skipped test in pytest junit XML files and block on any skip it does not permit.

Public CI skips tests whose private artifacts (checkpoints, OOD references, cohorts, derived meshes) stay out of the
repository. A private validation run must not: it runs on the host that holds them, so a skip there means a mandatory
artifact, dataset or dependency is missing, and model promotion must not rely on that run. This gate reads the run's
junit files, records each skip with its exact reason (the skip ledger), and exits 1 if any skip falls outside the
short list below. Each permitted skip needs an owner action that a validation run may not take on its own.

Usage: python -m scripts.private_validation_gate <junit.xml>... [--output ledger.json]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET  # reads only junit files this host's own pytest run wrote
from pathlib import Path

PERMITTED = (
    ("OWNER_OPT_IN", re.compile(r"set MEDTWIN_TEST_(?:WSL|RADGRAPH)=1 to run")),
    ("HOST_PRIVILEGE_SYMLINK", re.compile(r"this account cannot create symbolic links")),
)


def _reason(skipped: ET.Element) -> str:
    reason = skipped.get("message") or ""
    if reason == "collection skipped":  # a module-level skip: pytest stores the (path, line, reason) tuple as text
        try:
            reason = str(ast.literal_eval(skipped.text or "")[2])
        except (ValueError, SyntaxError, IndexError, TypeError):
            reason = skipped.text or ""
    return reason.removeprefix("Skipped: ")


def read(junit: Path) -> tuple[dict, list[dict]]:
    root = ET.parse(junit).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    totals = {key: sum(int(suite.get(key, 0)) for suite in suites) for key in ("tests", "failures", "errors", "skipped")}
    summary = {"file": junit.name, "sha256": hashlib.sha256(junit.read_bytes()).hexdigest(), **totals}
    rows = []
    for case in root.iter("testcase"):
        for skipped in case.findall("skipped"):
            reason = _reason(skipped)
            category = next((name for name, pattern in PERMITTED if pattern.search(reason)), "BLOCKING")
            test = "::".join(part for part in (case.get("classname"), case.get("name")) if part)
            rows.append({"suite": junit.name, "test": test, "type": skipped.get("type", ""), "reason": reason,
                         "category": category})
    return summary, rows


def gate(paths: list[Path]) -> dict:
    summaries, skips = [], []
    for path in paths:
        summary, rows = read(path)
        summaries.append(summary)
        skips.extend(rows)
    blocking = [row for row in skips if row["category"] == "BLOCKING"]
    failing = sum(s["failures"] + s["errors"] for s in summaries)
    return {"junit": summaries, "skips": skips, "blocking_skips": len(blocking), "permitted_skips": len(skips) - len(blocking),
            "failures_and_errors": failing,
            "verdict": "PASS" if not blocking and not failing else "BLOCKED",
            "permitted_categories": {name: pattern.pattern for name, pattern in PERMITTED}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("junit", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, help="write the ledger as JSON (never overwrites)")
    args = parser.parse_args(argv)
    result = gate(args.junit)
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
            handle.write("\n")
    for row in result["skips"]:
        print(f"{row['category']:24} {row['test']}  --  {row['reason']}")
    for s in result["junit"]:
        print(f"{s['file']}: tests {s['tests']}, failures {s['failures']}, errors {s['errors']}, skipped {s['skipped']}")
    print(f"PRIVATE VALIDATION {result['verdict']}: {result['blocking_skips']} blocking skips, "
          f"{result['permitted_skips']} permitted, {result['failures_and_errors']} failures and errors")
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
