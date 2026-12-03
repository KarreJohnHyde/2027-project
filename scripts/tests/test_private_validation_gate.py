"""The private-validation gate blocks on every skip except the owner-action exceptions, and on any failure."""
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
<testcase classname="tests.test_wsl" name="test_medspacy" time="0.0">
  <skipped type="pytest.skip" message="set MEDTWIN_TEST_WSL=1 to run medSpaCy in WSL without unverified MedCAT">t</skipped>
</testcase>
<testcase classname="tests.test_uploads" name="test_link" time="0.0">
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
    assert by_test["tests.test_wsl::test_medspacy"]["category"] == "OWNER_OPT_IN"
    assert by_test["tests.test_uploads::test_link"]["category"] == "HOST_PRIVILEGE_SYMLINK"
    assert (result["blocking_skips"], result["permitted_skips"], result["verdict"]) == (2, 2, "BLOCKED")
    assert result["junit"][0]["tests"] == 5 and len(result["junit"][0]["sha256"]) == 64


def test_only_permitted_skips_and_no_failures_pass(tmp_path):
    body = JUNIT.format(failures=0, skipped=2)
    for blocked in ("test_checkpoint", "tests.test_monai"):
        start = body.index(f'name="{blocked}"')
        body = body[:body.rindex("<testcase", 0, start)] + body[body.index("</testcase>", start) + len("</testcase>"):]
    assert gate.gate([write(tmp_path, body=body)])["verdict"] == "PASS"


def test_a_failure_blocks_even_without_skips(tmp_path):
    body = '<testsuite errors="0" failures="1" skipped="0" tests="1"><testcase classname="a" name="b"/></testsuite>'
    result = gate.gate([write(tmp_path, body=body)])
    assert (result["failures_and_errors"], result["verdict"]) == (1, "BLOCKED")


def test_main_returns_1_when_blocked_and_never_overwrites_the_ledger(tmp_path, capsys):
    junit, ledger = write(tmp_path), tmp_path / "ledger.json"
    assert gate.main([str(junit), "--output", str(ledger)]) == 1
    assert json.loads(ledger.read_text(encoding="utf-8"))["verdict"] == "BLOCKED"
    assert "PRIVATE VALIDATION BLOCKED: 2 blocking skips" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        gate.main([str(junit), "--output", str(ledger)])
