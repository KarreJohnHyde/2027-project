"""Attack the evidence verifier with tampered, skipped, stale and failing records."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("playbook_evidence", Path(__file__).parents[1] / "playbook_evidence.py")
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)


def bound_record(tmp_path, state="", exit_code=0):
    (tmp_path / "log.txt").write_text("Synthetic verifier fixture; no patient data.\n")
    (tmp_path / "junit.xml").write_text(f'<testsuites tests="9999"><testsuite><testcase classname="fictional.test" name="test_example">{state}</testcase></testsuite></testsuites>')
    snapshot = {"fixture.py": "a"*64}
    record = {"schema_version": "medtwin.test-evidence.v1", "exit_code": exit_code, "source_snapshot": snapshot,
              "source_snapshot_sha256": evidence.canonical_hash(snapshot), "source_unchanged_during_run": True}
    for key, name in (("log", "log.txt"), ("junit", "junit.xml")):
        record[key] = {"path": name, "sha256": evidence.digest(tmp_path / name)}
    return record, snapshot


def test_only_actual_junit_testcases_are_counted_not_self_reported_totals(tmp_path):
    record, snapshot = bound_record(tmp_path)
    result = evidence.verify_record(record, snapshot, tmp_path)
    assert result["valid"] and result["counts"] == {"passed": 1, "failed": 0, "errors": 0, "skipped": 0}
    assert result["passed_test_ids"] == ["fictional.test.test_example"]


@pytest.mark.parametrize("state,exit_code", [('<failure/>', 0), ('<error/>', 0), ('<skipped/>', 0), ('', 3), ('', True)])
def test_failure_skip_error_or_nonzero_exit_never_becomes_verified(tmp_path, state, exit_code):
    record, snapshot = bound_record(tmp_path, state, exit_code)
    result = evidence.verify_record(record, snapshot, tmp_path)
    assert not result["valid"] and not result["passed_test_ids"]


@pytest.mark.parametrize("kind", ["artifact", "snapshot", "snapshot_hash", "race", "traversal"])
def test_changed_evidence_source_or_unsafe_path_fails_closed(tmp_path, kind):
    record, snapshot = bound_record(tmp_path)
    if kind == "artifact": (tmp_path / "log.txt").write_text("tampered")
    if kind == "snapshot": snapshot = {"fixture.py": "b"*64}
    if kind == "snapshot_hash": record["source_snapshot_sha256"] = "f"*64
    if kind == "race": record["source_unchanged_during_run"] = False
    if kind == "traversal": record["log"]["path"] = "../log.txt"
    assert not evidence.verify_record(record, snapshot, tmp_path)["valid"]


def test_xml_external_entities_and_empty_suites_are_refused():
    for raw in (b'<!DOCTYPE root [<!ENTITY x SYSTEM "file:///private">]><testsuites/>', b'<testsuites/>'):
        with pytest.raises(ValueError): evidence.junit_counts(raw)


def test_missing_work_orders_and_missing_test_ids_do_not_complete_programme(tmp_path):
    record, snapshot = bound_record(tmp_path)
    ids = ["MT-000", "MT-005", "MT-010", *[f"MT-{i:03}" for i in range(20, 201, 10)], "MT-075"]
    catalog = {"schema_version": "medtwin.playbook-catalog.v1", "work_orders": [
        {"id": identifier, "title": "Fictional task", "sources": ["fixture.py"],
         "required_test_ids": ["fictional.test.test_example"], "external_gates": ["INDEPENDENT_REVIEW_NOT_RUN"]} for identifier in ids]}
    result = evidence.matrix(catalog, [record], snapshot, tmp_path)
    assert len(result["work_orders"]) == 23 and not result["programme_complete"]
    assert all(t["software_state"] == "LOCALLY_VERIFIED" and t["completion_state"] == "BLOCKED" for t in result["work_orders"])
    catalog["work_orders"][0]["required_test_ids"] = ["fictional.test.unexecuted"]
    assert evidence.matrix(catalog, [record], snapshot, tmp_path)["work_orders"][0]["software_state"] == "IMPLEMENTED_UNVERIFIED"
    catalog["work_orders"].pop()
    with pytest.raises(ValueError, match="WORK_ORDERS_MISSING"): evidence.matrix(catalog, [record], snapshot, tmp_path)


def test_catalog_acceptance_ids_resolve_to_actual_test_declarations():
    import ast
    import json
    import re
    root = Path(__file__).resolve().parents[2]
    catalog = json.loads((root / evidence.CATALOG).read_text(encoding="utf-8"))
    snapshot = evidence.source_snapshot(root)
    for task in catalog["work_orders"]:
        assert all(source in snapshot for source in task["sources"]), task["id"]
        for test_id in task["required_test_ids"]:
            if ".spec.mjs." in test_id:
                filename, name = test_id.split(".spec.mjs.", 1)
                path = root / "tools/browser-qa/e2e" / (filename + ".spec.mjs")
                declared = re.findall(r'test\("([^"\n]+)"', path.read_text(encoding="utf-8"))
            else:
                module, name = test_id.rsplit(".", 1)
                path = root / (module.replace(".", "/") + ".py")
                declared = [node.name for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
            assert name in declared, f"Unresolvable acceptance test: {test_id}"
