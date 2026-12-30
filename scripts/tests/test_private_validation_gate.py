"""The private-validation gate blocks on every skip except the owner-action exceptions, and on any failure."""
import hashlib
import json

import pytest

from scripts import private_validation_gate as gate

JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" errors="0" failures="{failures}" skipped="{skipped}" tests="5">
<testcase classname="tests.test_a" name="test_runs" time="0.1"/>
<testcase classname="tests.test_a" name="test_checkpoint" time="0.0">
  <skipped type="pytest.skip" message="Private local artifact not present on this host: D:/x/model.pt">t.py:9: x</skipped>
</testcase>
<testcase classname="" name="tests.test_monai" time="0.0">
  <skipped message="collection skipped">('D:\\\\t\\\\test_monai.py', 9, "Skipped: could not import 'monai': No module")</skipped>
</testcase>
<testcase classname="tests.test_clinical_nlp_adapter" name="test_real_medspacy_without_unverified_medcat_in_wsl" time="0.0">
  <skipped type="pytest.skip" message="set MEDTWIN_TEST_WSL=1 to run medSpaCy in WSL without unverified MedCAT">t</skipped>
</testcase>
<testcase classname="backend.tests.test_managed_upload_reads" name="test_symbolic_link_is_refused_even_when_it_points_inside" time="0.0">
  <skipped type="pytest.skip" message="this account cannot create symbolic links">t</skipped>
</testcase>
</testsuite></testsuites>
"""


def write(tmp_path, name="junit.xml", failures=0, body=None):
    path = tmp_path / name
    path.write_text(body or JUNIT.format(failures=failures, skipped=4), encoding="utf-8")
    return path


def test_each_skip_is_recorded_with_its_exact_reason_and_category(tmp_path):
    result = gate.gate([write(tmp_path)])
    by_test = {row["test"]: row for row in result["skips"]}
    assert by_test["tests.test_a::test_checkpoint"]["category"] == "BLOCKING"
    assert by_test["tests.test_a::test_checkpoint"]["reason"].endswith("D:/x/model.pt")
    assert by_test["tests.test_monai"]["reason"] == "could not import 'monai': No module"
    assert by_test["tests.test_monai"]["category"] == "BLOCKING"
    assert by_test["tests.test_clinical_nlp_adapter::test_real_medspacy_without_unverified_medcat_in_wsl"]["category"] == "OWNER_OPT_IN"
    assert by_test["backend.tests.test_managed_upload_reads::test_symbolic_link_is_refused_even_when_it_points_inside"]["category"] == "HOST_PRIVILEGE_SYMLINK"
    assert (result["blocking_skips"], result["permitted_skips"], result["verdict"]) == (2, 2, "BLOCKED")
    assert result["junit"][0]["tests"] == 5 and len(result["junit"][0]["sha256"]) == 64


def test_only_permitted_skips_and_no_failures_pass(tmp_path):
    body = JUNIT.format(failures=0, skipped=2).replace('tests="5"', 'tests="3"')
    for blocked in ("test_checkpoint", "tests.test_monai"):
        start = body.index(f'name="{blocked}"')
        body = body[:body.rindex("<testcase", 0, start)] + body[body.index("</testcase>", start) + len("</testcase>"):]
    assert gate.gate([write(tmp_path, body=body)])["verdict"] == "PASS"


def test_a_failure_blocks_even_without_skips(tmp_path):
    body = ('<testsuite errors="0" failures="1" skipped="0" tests="1">'
            '<testcase classname="a" name="b"><failure/></testcase></testsuite>')
    result = gate.gate([write(tmp_path, body=body)])
    assert (result["failures_and_errors"], result["verdict"]) == (1, "BLOCKED")


@pytest.mark.parametrize("body", [
    "<testsuites/>",
    '<testsuite errors="0" failures="0" skipped="0" tests="0"/>',
    JUNIT.format(failures=0, skipped=0),
    JUNIT.format(failures=0, skipped=4).replace('failures="0"', 'failures="-1"'),
    JUNIT.format(failures=0, skipped=4).replace('tests="5"', 'tests="2"'),
])
def test_incomplete_or_inconsistent_reports_block(tmp_path, body):
    result = gate.gate([write(tmp_path, body=body)])
    assert result["verdict"] == "BLOCKED"
    assert len(result["invalid_reports"]) == 1


def test_permitted_reason_is_scoped_to_the_known_test(tmp_path):
    body = JUNIT.replace('test_real_medspacy_without_unverified_medcat_in_wsl', 'test_required_checkpoint')
    result = gate.gate([write(tmp_path, body=body.format(failures=0, skipped=4))])
    assert result["blocking_skips"] == 3
    assert result["permitted_skips"] == 1


def test_ledger_retains_valid_reports_when_another_report_is_missing(tmp_path):
    result = gate.gate([write(tmp_path), tmp_path / "missing.xml"])
    assert result["verdict"] == "BLOCKED"
    assert len(result["junit"]) == 1
    assert result["invalid_reports"][0]["file"] == "missing.xml"


def test_an_all_skipped_run_is_blocked_and_still_lists_the_skip(tmp_path):
    body = ('<testsuite errors="0" failures="0" skipped="1" tests="1">'
            '<testcase classname="tests.test_radgraph_adapter" name="test_real_radgraph_on_the_demo_ct_report">'
            '<skipped message="set MEDTWIN_TEST_RADGRAPH=1 to run the RadGraph-XL model"/>'
            '</testcase></testsuite>')
    result = gate.gate([write(tmp_path, body=body)])
    assert result["verdict"] == "BLOCKED"
    assert result["permitted_skips"] == 1
    assert result["invalid_reports"][0]["reason"] == "no executed testcases in JUnit report"


def test_main_returns_1_when_blocked_and_never_overwrites_the_ledger(tmp_path, capsys):
    junit, ledger = write(tmp_path), tmp_path / "ledger.json"
    assert gate.main([str(junit), "--output", str(ledger)]) == 1
    assert json.loads(ledger.read_text(encoding="utf-8"))["verdict"] == "BLOCKED"
    assert "PRIVATE SKIP AUDIT BLOCKED: 2 blocking skips" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        gate.main([str(junit), "--output", str(ledger)])


@pytest.fixture
def candidate_reports(tmp_path):
    candidate = "a" * 40
    paths = []
    for suite, target in gate.SUITES.items():
        report = write(tmp_path, f"{suite}.xml", body=(
            '<testsuite tests="1" failures="0" errors="0" skipped="0">'
            '<testcase name="test_fixture"/></testsuite>'
        ))
        paths.append(report)
        report.with_suffix(".receipt.json").write_text(json.dumps({
            "candidate": candidate, "suite": suite, "target": target, "exit_code": 0,
            "collected": 1, "deselected": 0, "private_artifacts_required": True,
            "postgres_verified": suite == "backend",
            "junit_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        }), encoding="utf-8")
    return candidate, paths


def test_release_acceptance_needs_both_complete_candidate_suites(candidate_reports):
    candidate, paths = candidate_reports
    passed = gate.gate(paths, candidate=candidate)
    assert passed["verdict"] == "PASS"
    assert passed["verified_suites"] == ["backend", "scripts"]
    assert gate.gate(paths[:1], candidate=candidate)["verdict"] == "BLOCKED"
    assert gate.gate([paths[0], paths[0]], candidate=candidate)["verdict"] == "BLOCKED"
    assert gate.gate(paths, candidate="b" * 40)["verdict"] == "BLOCKED"


@pytest.mark.parametrize("change", [
    {"collected": 2}, {"deselected": 1}, {"exit_code": 2}, {"postgres_verified": False},
    {"private_artifacts_required": False}, {"junit_sha256": "0" * 64},
])
def test_release_acceptance_blocks_partial_or_unbound_reports(candidate_reports, change):
    candidate, paths = candidate_reports
    receipt = paths[0].with_suffix(".receipt.json")
    body = json.loads(receipt.read_text(encoding="utf-8"))
    receipt.write_text(json.dumps({**body, **change}), encoding="utf-8")
    result = gate.gate(paths, candidate=candidate)
    assert result["verdict"] == "BLOCKED" and result["verified_suites"] == ["scripts"]


def test_strict_open_check_runs_as_a_plain_script_and_fails_closed(tmp_path):
    """Run as documented (no PYTHONPATH): an unusable root must give a BLOCKED finding, not an import crash."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(gate.__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    junit = write(tmp_path)
    result = subprocess.run([sys.executable, "-I", str(root / "scripts" / "private_validation_gate.py"), str(junit),
                             "--candidate", "0" * 40, "--strict-open-root", str(tmp_path)],
                            cwd=root, env=env, capture_output=True, text=True, timeout=300, check=False)
    assert "ModuleNotFoundError" not in result.stderr
    assert result.returncode == 1
    assert "STRICT_OPEN OPEN_RESOURCE_" in result.stdout
