"""A load harness must propagate real failures and keep previous measurements."""
import importlib.util
from pathlib import Path
import sys

import pytest

spec = importlib.util.spec_from_file_location("db_pool_stress", Path(__file__).parents[1] / "db_pool_stress.py")
stress = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stress)


def baseline():
    return {"requests": 5, "status_counts": {"200": 3, "404": 1, "422": 1},
            "login": {"attempts": 1, "failures": 0}, "server_pool": {"timeouts": 0}, "pool_timeout_log_lines": 0}


def test_explicit_refusal_is_not_a_server_failure():
    assert stress.failure_reasons(baseline()) == []


@pytest.mark.parametrize("kind", ["500", "503", "ReadError", "login", "pool", "metrics", "empty"])
def test_server_login_transport_or_missing_metrics_fail_the_profile(kind):
    value = baseline()
    if kind in {"500", "503", "ReadError"}: value["status_counts"][kind] = 1
    if kind == "login": value["login"]["failures"] = 1
    if kind == "pool": value["server_pool"]["timeouts"] = 1
    if kind == "metrics": value["server_pool"] = {}
    if kind == "empty": value["requests"] = 0
    assert stress.failure_reasons(value)


def test_harness_refuses_existing_measurements_before_starting_any_server(tmp_path, monkeypatch):
    output = tmp_path / "existing.json"; output.write_bytes(b"previous evidence")
    monkeypatch.setattr(sys, "argv", ["db_pool_stress.py", "--out", str(output)])
    monkeypatch.setattr(stress, "start_backend", lambda *args: pytest.fail("Existing evidence must be checked before startup"))
    with pytest.raises(SystemExit): stress.main()
    assert output.read_bytes() == b"previous evidence"
