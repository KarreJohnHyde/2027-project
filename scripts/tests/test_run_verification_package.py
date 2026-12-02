"""Helpers of scripts/run_verification_package.py: the fixes for Codex's P0-1 review findings D1-D3."""
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
import run_verification_package as rv  # noqa: E402


def make_db(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
        connection.execute("CREATE TABLE cases (id INTEGER PRIMARY KEY, title TEXT)")
        connection.executemany("INSERT INTO users (name) VALUES (?)", [("synthetic-a",), ("synthetic-b",)])
        connection.execute("INSERT INTO cases (title) VALUES ('synthetic case')")


def test_database_snapshot_counts_rows_per_table_and_detects_a_changed_row(tmp_path):
    db = tmp_path / "app.db"
    make_db(db)
    before = rv.database_snapshot(db)
    assert before["integrity"] == "ok" and {name: sum(rows.values()) for name, rows in before["tables"].items()} == {"cases": 1, "users": 2}
    with sqlite3.connect(db) as connection:
        connection.execute("UPDATE users SET name = 'synthetic-c' WHERE id = 2")
    comparison = rv.compare_databases(before, rv.database_snapshot(db))
    assert comparison["tables"]["users"] == {"rows_before": 2, "rows_after": 2, "rows_no_longer_present": 1, "rows_new_or_changed": 1}
    assert comparison["tables"]["cases"]["rows_no_longer_present"] == 0


def test_database_snapshot_reads_inside_one_transaction(tmp_path, monkeypatch):
    db = tmp_path / "app.db"
    make_db(db)
    statements = []
    real_connect = sqlite3.connect

    def tracing_connect(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        connection.set_trace_callback(statements.append)
        return connection

    monkeypatch.setattr(rv.sqlite3, "connect", tracing_connect)
    rv.database_snapshot(db)
    assert statements[0] == "BEGIN" and statements[-1] == "COMMIT"


def test_uploads_are_compared_by_content_even_when_size_and_time_are_unchanged(tmp_path):
    # Regression (Codex review D1): the P0-1 runner compared size and mtime only.
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    stored = uploads / "object.bin"
    stored.write_bytes(b"AAAA")
    stat = stored.stat()
    before = rv.uploads_snapshot(uploads)
    stored.write_bytes(b"BBBB")  # same size
    os.utime(stored, ns=(stat.st_atime_ns, stat.st_mtime_ns))  # same timestamps
    comparison = rv.compare_uploads(before, rv.uploads_snapshot(uploads))
    assert comparison["content_changed"] == ["object.bin"] and comparison["removed"] == [] and comparison["added"] == []


def test_installed_packages_are_captured_or_the_failure_is_recorded(monkeypatch):
    # Regression (Codex review D3): a failed pip freeze became an empty package list.
    captured = rv.installed_packages()
    assert captured["status"] == "CAPTURED" and captured["count"] > 10 and "pytest==" in captured["packages"]

    def broken():
        raise OSError("metadata unreadable")

    monkeypatch.setattr(rv.metadata, "distributions", broken)
    failed = rv.installed_packages()
    assert failed["status"] == "CAPTURE_FAILED" and "metadata unreadable" in failed["error"] and failed["packages"] is None
    monkeypatch.setattr(rv.metadata, "distributions", lambda: [])
    assert rv.installed_packages()["status"] == "CAPTURE_FAILED"


def test_the_exit_status_requires_tests_package_verification_and_preservation_to_succeed():
    passed = {"all_passed": True}
    verified = {"built": True, "verify_exit": 0}
    assert rv.overall_exit(passed, verified, True, True) == 0
    assert rv.overall_exit(passed, {"built": False, "reason": "TREE_DIRTY_AFTER_TESTS"}, True, True) == 1
    assert rv.overall_exit(passed, {"built": True, "verify_exit": 1}, True, True) == 1
    assert rv.overall_exit({"all_passed": False}, verified, True, True) == 1
    assert rv.overall_exit(passed, verified, False, True) == 1
    assert rv.overall_exit(passed, verified, True, False) == 1


def test_preservation_refuses_schema_only_changes_and_new_rows(tmp_path):
    db = tmp_path / "app.db"
    make_db(db)
    before = rv.database_snapshot(db)
    preservation = {
        "database": rv.compare_databases(before, before),
        "uploads": rv.compare_uploads({}, {}),
        "checkpoints": {"registered": 1, "hash_matches_registry": 1, "changed_during_run": []},
    }
    assert rv.preservation_passed(preservation)
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE INDEX users_name ON users(name)")
    preservation["database"] = rv.compare_databases(before, rv.database_snapshot(db))
    assert preservation["database"]["rows_no_longer_present"] == 0
    assert not rv.preservation_passed(preservation)
    with sqlite3.connect(db) as connection:
        connection.execute("DROP INDEX users_name")
        connection.execute("INSERT INTO users (name) VALUES ('extra')")
    preservation["database"] = rv.compare_databases(before, rv.database_snapshot(db))
    assert preservation["database"]["schema_unchanged"]
    assert preservation["database"]["rows_new_or_changed"] == 1
    assert not rv.preservation_passed(preservation)


def test_postgres_preflight_reports_reachability_without_credentials():
    import socket

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    try:
        ok, detail = rv.postgres_reachable(f"postgresql+psycopg://user:secret@127.0.0.1:{port}/db")
        assert ok and detail == f"127.0.0.1:{port} reachable" and "secret" not in detail
    finally:
        listener.close()
    ok, detail = rv.postgres_reachable(f"postgresql+psycopg://user:secret@127.0.0.1:{port}/db", timeout=0.5)
    assert not ok and "unreachable" in detail and "secret" not in detail


GIB = 2**30


def snapshot(ram=8.0, out=50.0, temp=40.0, others=()):
    return {"available_bytes": None if ram is None else int(ram * GIB), "output_free_bytes": None if out is None else int(out * GIB),
            "temp_free_bytes": None if temp is None else int(temp * GIB), "other_suites": None if others is None else list(others)}


import pytest  # noqa: E402


@pytest.mark.parametrize("ram, outcome", [(0.6, "DEFER_LOW_RAM"), (1.8, "DEFER_LOW_RAM"), (5.99, "DEFER_LOW_RAM"),
                                          (6.0, "ADMIT"), (12.0, "ADMIT")])
def test_admission_defers_on_low_ram_and_admits_at_or_above_the_floor(ram, outcome):
    # 2026-11-22: a full run beside two trainers fell to 0.1-0.7 GiB available; nine tests failed on resource admission alone.
    record = rv.admission_decision(snapshot(ram=ram), 6.0, 5.0)
    assert record["outcome"] == outcome
    assert (record["reasons"] == ["AVAILABLE_RAM_BELOW_FLOOR"]) == (outcome == "DEFER_LOW_RAM")


def test_admission_defers_on_low_disk_at_the_output_or_temp_volume():
    assert rv.admission_decision(snapshot(out=4.9), 6.0, 5.0)["reasons"] == ["OUTPUT_FREE_BYTES_BELOW_FLOOR"]
    record = rv.admission_decision(snapshot(temp=0.5), 6.0, 5.0)
    assert record["outcome"] == "DEFER_LOW_DISK" and record["reasons"] == ["TEMP_FREE_BYTES_BELOW_FLOOR"]
    assert rv.admission_decision(snapshot(out=5.0, temp=5.0), 6.0, 5.0)["outcome"] == "ADMIT"


def test_missing_telemetry_fails_closed_unless_that_check_is_switched_off():
    record = rv.admission_decision(snapshot(ram=None), 6.0, 5.0)
    assert record["outcome"] == "ERROR_TELEMETRY" and record["reasons"] == ["MISSING_AVAILABLE_BYTES"]
    assert rv.admission_decision(snapshot(out=None), 6.0, 5.0)["reasons"] == ["MISSING_OUTPUT_FREE_BYTES"]
    assert rv.admission_decision(snapshot(others=None), 6.0, 5.0)["reasons"] == ["MISSING_OTHER_SUITES"]
    assert rv.admission_decision(snapshot(ram=None), 0, 5.0)["outcome"] == "ADMIT"  # RAM check off: its gap is irrelevant
    assert rv.admission_decision(snapshot(out=None, temp=None), 6.0, 0)["outcome"] == "ADMIT"


def test_another_verification_run_defers_first_and_every_reason_is_kept():
    record = rv.admission_decision(snapshot(ram=1.0, temp=1.0, others=[4242]), 6.0, 5.0)
    assert record["outcome"] == "DEFER_ACTIVE_SUITE"
    assert record["reasons"] == ["ANOTHER_VERIFICATION_RUN_ACTIVE", "AVAILABLE_RAM_BELOW_FLOOR", "TEMP_FREE_BYTES_BELOW_FLOOR"]


@pytest.mark.parametrize("ram_floor, disk_floor", [(-1, 5.0), (6.0, float("nan")), ("6", 5.0), (None, 5.0)])
def test_invalid_thresholds_are_a_configuration_error_not_an_admission(ram_floor, disk_floor):
    assert rv.admission_decision(snapshot(), ram_floor, disk_floor)["outcome"] == "ERROR_CONFIGURATION"


def test_admission_is_pure_and_repeatable():
    measured = snapshot(ram=1.8, others=[7])
    frozen = {key: (list(value) if isinstance(value, list) else value) for key, value in measured.items()}
    first, second = rv.admission_decision(measured, 6.0, 5.0), rv.admission_decision(measured, 6.0, 5.0)
    assert first == second and measured == frozen and first["outcome"] in rv.ADMISSION_OUTCOMES
    assert "1.8 GiB available" in rv.describe_admission(first)


def test_failed_measurements_become_missing_never_guessed(monkeypatch, tmp_path):
    import psutil

    def broken(*args, **kwargs):
        raise OSError("telemetry unavailable")

    monkeypatch.setattr(psutil, "virtual_memory", broken)
    monkeypatch.setattr(psutil, "process_iter", broken)
    measured = rv.measure_admission(tmp_path / "not-yet-created" / "out")
    assert measured["available_bytes"] is None and measured["other_suites"] is None
    assert measured["output_free_bytes"] > 0  # the nearest existing folder's volume is measured
    assert rv.admission_decision(measured, 6.0, 5.0)["outcome"] == "ERROR_TELEMETRY"


def test_a_deferred_run_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(rv, "measure_admission", lambda out: snapshot(ram=0.6))
    monkeypatch.setattr(rv, "running_trainers", lambda: [{"pid": 1, "module": "ml_training.segment"}])
    with pytest.raises(SystemExit) as stopped:
        rv.main(["--out", str(tmp_path / "pkg")])
    assert str(stopped.value).startswith("PREFLIGHT_DEFER_LOW_RAM") and "ml_training.segment" in str(stopped.value)
    assert not (tmp_path / "pkg").exists()


def test_running_trainers_records_only_the_training_module_and_pid(monkeypatch):
    class Fake:
        def __init__(self, pid, cmdline):
            self.info = {"pid": pid, "cmdline": cmdline}

    processes = [Fake(1, ["python.exe", "-m", "ml_training.segment", "--output", "private-looking-path"]),
                 Fake(2, ["python.exe", "-m", "pytest", "backend/tests"]),
                 Fake(3, None),
                 Fake(4, ["python.exe", "-m", "ml_training.gpu_guard", "--session", "x", "--", "python.exe", "-m", "ml_training.segment"])]
    import psutil

    monkeypatch.setattr(psutil, "process_iter", lambda attrs: iter(processes))
    assert rv.running_trainers() == [{"pid": 1, "module": "ml_training.segment"}, {"pid": 4, "module": "ml_training.gpu_guard"}]


def test_checksums_cover_the_final_contents_and_skip_scratch_state(tmp_path):
    # Regression (Codex review D2): SHA256SUMS was written before the runner's last log line.
    (tmp_path / "runner.log").write_bytes(b"start\n")
    (tmp_path / "e2e-state").mkdir()
    (tmp_path / "e2e-state" / "scratch.txt").write_bytes(b"disposable")
    with (tmp_path / "runner.log").open("ab") as handle:
        handle.write(b"done\n")
    target = rv.write_checksums(tmp_path, exclude=("e2e-state",))
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines == [hashlib.sha256(b"start\ndone\n").hexdigest() + "  runner.log"]
