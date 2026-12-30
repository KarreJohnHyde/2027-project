"""The maintained portable PostgreSQL harness keeps its evidence when it refuses, fails or is interrupted.

All host operations are replaced by a fake, so these tests start no server and need no PostgreSQL."""
import importlib.util
import json
import os
import secrets
import signal
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("portable_postgres_run", Path(__file__).parents[1]/"portable_postgres_run.py")
harness = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = harness  # dataclasses resolve postponed annotations through sys.modules
spec.loader.exec_module(harness)

SECRET = f"synthetic-{secrets.token_hex(6)}"  # a fresh synthetic test password for each run
SHA = "0123456789abcdef0123456789abcdef01234567"


class FakeProcess:
    def __init__(self, exit_code=0, interrupt=False):
        self.pid, self.exit_code, self.interrupt, self.finished = 4242, exit_code, interrupt, False

    def wait(self):
        if self.interrupt:
            raise KeyboardInterrupt
        self.finished = True
        return self.exit_code

    def poll(self):
        return self.exit_code if self.finished else None


class FakeHost:
    def __init__(self, *, mains=True, port_busy=False, running=0, available=(9.0, 9.0), start_exit=0,
                 prepare_error=None, process=None, child_output="", secret=SECRET, kill_error=None, stop_exit=0,
                 stop_error=None, left_after_stop=0, lock_busy=False, child_error="", descendants=0, descendant_survivors=0,
                 stop_signal=False):
        self.mains, self.port_busy, self.running = mains, port_busy, running
        self.available = list(available)
        self.start_exit, self.prepare_error = start_exit, prepare_error
        self.process = process or FakeProcess()
        self.child_output = child_output
        self.calls, self.spawned, self.killed = [], None, []
        self.data_directory = Path("synthetic-cluster")
        self.standby = []
        self.secret_value, self.kill_error = secret, kill_error
        self.stop_exit, self.stop_error, self.left_after_stop = stop_exit, stop_error, left_after_stop
        self.lock_busy, self.locked, self.lock_held_at_stop = lock_busy, False, None
        self.child_error = child_error
        # Processes the tests started that outlive the test process; they hold its output files open.
        self.descendants, self.descendant_survivors, self.descendant_kills = descendants, descendant_survivors, []
        self.stop_signal = stop_signal

    def kill_descendants(self, process):
        self.descendant_kills.append(process.pid)
        self.output_at_descendant_kill = Path(self.stdout_path).read_text(encoding="utf-8")
        return {"found": self.descendants, "surviving": self.descendant_survivors}

    def exclusive(self):
        host = self

        class Lock:
            def __enter__(self):
                if host.lock_busy:
                    raise harness.HarnessRefusal("ANOTHER_RUNNER_ACTIVE")
                host.locked = True

            def __exit__(self, *exc):
                host.locked = False
        return Lock()

    def keep_awake(self):
        host = self

        class Awake:
            def __enter__(self): host.calls.append("awake")
            def __exit__(self, *exc): host.calls.append("asleep-allowed")
        return Awake()

    def standby_events(self, since):
        return self.standby

    def on_mains(self): return self.mains
    def port_in_use(self, port): return self.port_busy
    def portable_postgres_count(self): return self.left_after_stop if "stop" in self.calls else self.running
    def available_gib(self): return self.available.pop(0) if len(self.available) > 1 else self.available[0]
    def postgres_working_set_mb(self): return 120
    def secret(self): return self.secret_value

    def start_server(self, port, log_dir):
        self.calls.append("start"); return self.start_exit

    def stop_server(self, log_dir):
        self.calls.append("stop")
        self.lock_held_at_stop = self.locked
        for _ in range(int(self.stop_signal)):
            signal.raise_signal(signal.SIGINT)  # a real Ctrl+C arriving while pg_ctl stops the server
        if self.stop_error:
            raise self.stop_error
        return self.stop_exit

    def prepare_database(self, port, run_id, password):
        self.calls.append("prepare")
        if self.prepare_error:
            raise self.prepare_error
        return {"version": "PostgreSQL 16.16 synthetic", "listen_addresses": "127.0.0.1", "server_addr": "127.0.0.1/32"}

    def spawn(self, argv, cwd, env, stdout_path, stderr_path):
        self.calls.append("spawn")
        self.spawned, self.stdout_path = {"argv": argv, "cwd": cwd, "env": env}, stdout_path
        Path(stdout_path).write_text(self.child_output, encoding="utf-8")
        Path(stderr_path).write_text(self.child_error, encoding="utf-8")
        return self.process

    def kill_tree(self, process):
        self.killed.append(process.pid)
        if self.kill_error:
            raise self.kill_error
        process.finished = True


def config(tmp_path, **overrides):
    values = {"evidence_dir": tmp_path/"evidence"/"run-1", "repository_root": tmp_path/"repository",
              "python": Path("python"), "tests": ("tests/test_example.py",), "sample_seconds": 0.01, "settle_seconds": 0}
    values.update(overrides)
    return harness.RunConfig(**values)


def receipt(cfg):
    files = list(cfg.evidence_dir.glob("pg-portable-receipt-*.json"))
    assert len(files) == 1
    return json.loads(files[0].read_text(encoding="utf-8"))


@pytest.mark.parametrize("host, code", [
    (FakeHost(mains=False), "NOT_ON_MAINS"),
    (FakeHost(port_busy=True), "PORT_IN_USE"),
    (FakeHost(running=1), "PORTABLE_POSTGRES_ALREADY_RUNNING"),
])
def test_a_refusal_before_start_is_recorded_in_a_new_evidence_directory(tmp_path, host, code):
    cfg = config(tmp_path)
    assert not cfg.evidence_dir.parent.exists()
    assert harness.run(cfg, host) == harness.EXIT_REFUSED
    result = receipt(cfg)
    assert (result["status"], result["phase"], result["error"]["code"]) == ("REFUSED", "preflight", code)
    assert host.calls == [] and host.spawned is None


def test_admission_is_refused_below_the_floor_after_start_and_the_server_is_stopped(tmp_path):
    host, cfg = FakeHost(available=(9.0, 5.99)), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_REFUSED
    result = receipt(cfg)
    assert result["error"]["code"] == "ADMISSION_REFUSED" and "5.99" in result["error"]["message"]
    assert result["available_gib_after_start"] == 5.99 and result["pg_ctl_stop_exit"] == 0
    assert host.calls == ["start", "prepare", "stop"] and host.spawned is None


@pytest.mark.parametrize("overrides, code", [
    ({"minimum_available_gib": 5.0}, "MINIMUM_BELOW_FLOOR"),
    ({"candidate": "7ab2d70", "tests": ()}, "CANDIDATE_REQUIRES_FULL_SHA"),
    ({"candidate": SHA}, "CANDIDATE_REQUIRES_FULL_SUITE"),
])
def test_unsafe_or_ambiguous_requests_are_refused_before_anything_starts(tmp_path, overrides, code):
    host, cfg = FakeHost(), config(tmp_path, **overrides)
    assert harness.run(cfg, host) == harness.EXIT_REFUSED
    assert receipt(cfg)["error"]["code"] == code and host.calls == []


@pytest.mark.parametrize("overrides", [{"candidate": SHA, "tests": ()}, {}])
def test_every_run_needs_a_fresh_evidence_directory_and_leaves_the_old_evidence_alone(tmp_path, overrides):
    cfg = config(tmp_path, **overrides)
    cfg.evidence_dir.mkdir(parents=True); (cfg.evidence_dir/"earlier.log").write_text("kept", encoding="utf-8")
    host = FakeHost()
    assert harness.run(cfg, host) == harness.EXIT_REFUSED
    assert sorted(path.name for path in cfg.evidence_dir.iterdir()) == ["earlier.log"]
    assert (cfg.evidence_dir/"earlier.log").read_text(encoding="utf-8") == "kept" and host.calls == []


def test_the_test_exit_code_and_output_are_kept_and_the_password_never_stays_in_evidence(tmp_path):
    output = f"FAILED tests/test_example.py::test_one - url postgresql://medtwin_test:{SECRET}@127.0.0.1\n1 failed, 3 passed\n"
    host, cfg = FakeHost(process=FakeProcess(exit_code=1), child_output=output), config(tmp_path)
    assert harness.run(cfg, host) == 1
    result = receipt(cfg)
    assert (result["status"], result["test_exit"], result["test_tail"]) == ("COMPLETED", 1, "1 failed, 3 passed")
    assert host.spawned["env"]["MEDTWIN_TEST_POSTGRES_URL"].endswith("@127.0.0.1:55432/medtwin_acceptance")
    assert "PGPASSWORD" not in host.spawned["env"]
    log = (cfg.evidence_dir/"backend-pg.log").read_text(encoding="utf-8")
    assert "medtwin_test:***@127.0.0.1" in log and result["scrubbed_files"] == ["backend-pg.log"]
    assert all(SECRET not in path.read_text(encoding="utf-8", errors="replace") for path in cfg.evidence_dir.iterdir())


def test_an_interrupted_run_terminates_the_test_process_and_still_stops_the_server(tmp_path):
    host, cfg = FakeHost(process=FakeProcess(interrupt=True)), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    result = receipt(cfg)
    assert (result["status"], result["phase"], result["test_process_killed"]) == ("INTERRUPTED", "tests", True)
    assert host.killed == [4242] and host.calls[-1] == "stop" and result["pg_ctl_stop_exit"] == 0


def test_an_unexpected_error_keeps_its_type_message_and_traceback(tmp_path):
    host, cfg = FakeHost(prepare_error=RuntimeError("synthetic identity failure")), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_HARNESS_ERROR
    error = receipt(cfg)["error"]
    assert (error["type"], error["message"]) == ("RuntimeError", "synthetic identity failure")
    assert "synthetic identity failure" in error["traceback"] and host.calls == ["start", "prepare", "stop"]


def test_a_failed_server_start_is_recorded_with_its_exit_code_and_a_stop_is_still_attempted(tmp_path):
    host, cfg = FakeHost(start_exit=1), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_REFUSED
    result = receipt(cfg)
    assert (result["error"]["code"], result["pg_ctl_start_exit"], result["phase"]) == ("PG_START_FAILED", 1, "start")
    assert host.calls == ["start", "stop"]


def test_focused_tests_run_from_the_named_checkout_and_candidates_use_the_private_runner(tmp_path):
    focused = config(tmp_path, tests=("tests/a.py", "tests/b.py::test_c"))
    argv, cwd, env = harness.test_command(focused, "run-id", Path("cluster"))
    assert cwd == focused.repository_root/"backend" and argv[-2:] == ["tests/a.py", "tests/b.py::test_c"]
    assert f"--junitxml={focused.evidence_dir/'junit-backend-pg.xml'}" in argv and env == {}
    candidate = config(tmp_path, candidate=SHA, tests=())
    argv, cwd, env = harness.test_command(candidate, "run-id", Path("cluster"))
    assert cwd == candidate.repository_root and argv[1:5] == ["-m", "scripts.private_validation_run", "backend", "--candidate"]
    assert env == {"MEDTWIN_PRIVATE_PG_RUN_ID": "run-id", "MEDTWIN_PRIVATE_PG_DATA_DIR": "cluster"}


def test_the_machine_is_kept_awake_only_while_the_tests_run(tmp_path):
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == 0
    assert host.calls == ["start", "prepare", "awake", "spawn", "asleep-allowed", "stop"]
    result = receipt(cfg)
    assert result["kept_awake"] is True and result["standby_events"] == [] and result["standby_during_run"] is False


def test_standby_during_a_run_is_recorded_beside_the_test_result(tmp_path):
    host, cfg = FakeHost(process=FakeProcess(exit_code=1)), config(tmp_path)
    host.standby = [{"time": "2026-12-05T20:10:21", "event": "ENTERED_STANDBY"},
                    {"time": "2026-12-05T20:12:09", "event": "EXITED_STANDBY"}]
    assert harness.run(cfg, host) == 1
    result = receipt(cfg)
    assert result["standby_during_run"] is True and result["standby_events"] == host.standby
    assert (result["status"], result["test_exit"]) == ("COMPLETED", 1)


def test_keeping_the_machine_awake_can_be_declined(tmp_path):
    host, cfg = FakeHost(), config(tmp_path, keep_awake=False)
    assert harness.run(cfg, host) == 0
    assert "awake" not in host.calls and receipt(cfg)["kept_awake"] is False


def test_memory_is_sampled_while_the_tests_run(tmp_path):
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == 0
    rows = (cfg.evidence_dir/"pg-portable-memory.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0] == "time,available_gib,postgres_mb" and len(rows) >= 2
    assert receipt(cfg)["memory_measure"] == "psutil.virtual_memory().available"


def test_a_failed_process_kill_still_stops_the_server_scrubs_the_evidence_and_writes_the_receipt(tmp_path):
    host = FakeHost(process=FakeProcess(interrupt=True), kill_error=PermissionError("access denied"),
                    child_output=f"url postgresql://medtwin_test:{SECRET}@127.0.0.1\n")
    cfg = config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    result = receipt(cfg)
    assert host.calls[-1] == "stop" and result["pg_ctl_stop_exit"] == 0 and result["scrubbed_files"] == ["backend-pg.log"]
    assert result["cleanup_complete"] is False and result["test_process_survived"] is True
    assert [(error["step"], error["type"]) for error in result["cleanup_errors"]] == [("kill_test_process", "PermissionError")]


def test_a_second_interrupt_during_the_clean_up_still_finishes_it(tmp_path):
    host = FakeHost(stop_error=KeyboardInterrupt(), child_output=f"url postgresql://medtwin_test:{SECRET}@127.0.0.1\n")
    cfg = config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    result = receipt(cfg)
    assert result["scrubbed_files"] == ["backend-pg.log"] and host.locked is False and result["cleanup_complete"] is False
    assert [(error["step"], error["type"]) for error in result["cleanup_errors"]] == [("stop_server", "KeyboardInterrupt")]
    assert (result["test_exit"], result["exit_code"]) == (0, harness.EXIT_INTERRUPTED)


def test_one_unreadable_evidence_file_does_not_stop_the_scrub_of_the_others(tmp_path, monkeypatch):
    leaked = f"url postgresql://medtwin_test:{SECRET}@127.0.0.1\n"
    host, cfg = FakeHost(child_output=leaked, child_error=leaked), config(tmp_path)
    real_read = Path.read_bytes

    def read_bytes(path):
        if path.name == "backend-pg.err":
            raise PermissionError("synthetic: file is locked")
        return real_read(path)

    monkeypatch.setattr(harness.Path, "read_bytes", read_bytes)
    assert harness.run(cfg, host) == harness.EXIT_HARNESS_ERROR
    monkeypatch.undo()
    result = receipt(cfg)
    assert result["scrubbed_files"] == ["backend-pg.log"] and result["unscrubbed_files"] == ["backend-pg.err"]
    assert SECRET not in (cfg.evidence_dir/"backend-pg.log").read_text(encoding="utf-8")
    assert result["cleanup_complete"] is False


def test_a_receipt_write_that_fails_after_reaching_the_file_leaves_no_success_receipt(tmp_path, monkeypatch, capsys):
    real_write = Path.write_text

    def write_text(path, text, *args, **kwargs):
        if path.name.startswith("pg-portable-receipt-"):
            real_write(path, text, *args, **kwargs)  # the content reached the file, then closing it failed
            raise OSError("synthetic: flush failed on close")
        return real_write(path, text, *args, **kwargs)

    monkeypatch.setattr(harness.Path, "write_text", write_text)
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_HARNESS_ERROR
    monkeypatch.undo()
    printed = json.loads(capsys.readouterr().out.split("RECEIPT: ", 1)[1])
    assert (printed["test_exit"], printed["exit_code"], printed["cleanup_complete"]) == (0, harness.EXIT_HARNESS_ERROR, False)
    assert [error["step"] for error in printed["cleanup_errors"]] == ["write_receipt"]
    assert sorted(path.name for path in cfg.evidence_dir.glob("pg-portable-receipt-*")) == []  # no file claims success


def test_an_interrupt_while_scrubbing_one_file_still_scrubs_and_lists_the_others(tmp_path, monkeypatch):
    leaked = f"url postgresql://medtwin_test:{SECRET}@127.0.0.1\n"
    host, cfg = FakeHost(child_output=leaked, child_error=leaked), config(tmp_path)
    real_read = Path.read_bytes

    def read_bytes(path):
        if path.name == "backend-pg.err":  # scrubbed first: the files are taken in name order
            raise KeyboardInterrupt
        return real_read(path)

    monkeypatch.setattr(harness.Path, "read_bytes", read_bytes)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    monkeypatch.undo()
    result = receipt(cfg)
    assert SECRET not in (cfg.evidence_dir/"backend-pg.log").read_text(encoding="utf-8")
    assert result["scrubbed_files"] == ["backend-pg.log"] and result["unscrubbed_files"] == ["backend-pg.err"]
    assert ("scrub_evidence", "KeyboardInterrupt") in [(error["step"], error["type"]) for error in result["cleanup_errors"]]


def test_an_interrupt_while_the_receipt_is_prepared_still_writes_and_prints_it(tmp_path, monkeypatch, capsys):
    real_redacted, raised = harness._redacted, []

    def redacted(value, secret):
        if not raised:
            raised.append(True)
            raise KeyboardInterrupt
        return real_redacted(value, secret)

    monkeypatch.setattr(harness, "_redacted", redacted)
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    printed = json.loads(capsys.readouterr().out.split("RECEIPT: ", 1)[1])
    assert printed == receipt(cfg)
    assert (printed["exit_code"], printed["cleanup_complete"]) == (harness.EXIT_INTERRUPTED, False)
    assert [(error["step"], error["type"]) for error in printed["cleanup_errors"]] == [("prepare_receipt", "KeyboardInterrupt")]


def test_a_ctrl_c_during_the_clean_up_waits_for_the_step_it_arrives_in(tmp_path):
    host, cfg = FakeHost(stop_signal=True), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    result = receipt(cfg)
    assert result["pg_ctl_stop_exit"] == 0 and host.locked is False  # pg_ctl's stop was not cut short
    assert [(error["step"], error["type"]) for error in result["cleanup_errors"]] == [("clean-up", "KeyboardInterrupt")]


def test_repeated_ctrl_c_during_the_clean_up_never_cuts_it_short(tmp_path):
    host, cfg = FakeHost(stop_signal=3), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    result = receipt(cfg)
    assert result["pg_ctl_stop_exit"] == 0 and host.locked is False
    assert [(error["step"], error["type"]) for error in result["cleanup_errors"]] == [("clean-up", "KeyboardInterrupt")]


def test_a_ctrl_c_while_the_receipt_is_written_is_recorded_in_it(tmp_path, monkeypatch, capsys):
    real_write, pressed = Path.write_text, []

    def write_text(path, text, *args, **kwargs):
        if path.name.startswith("pg-portable-receipt-") and not pressed:
            pressed.append(True)
            signal.raise_signal(signal.SIGINT)  # a real Ctrl+C arriving while the receipt is written
        return real_write(path, text, *args, **kwargs)

    monkeypatch.setattr(harness.Path, "write_text", write_text)
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_INTERRUPTED
    monkeypatch.undo()
    printed = json.loads(capsys.readouterr().out.split("RECEIPT: ", 1)[1])
    assert printed == receipt(cfg)
    assert (printed["exit_code"], printed["cleanup_complete"]) == (harness.EXIT_INTERRUPTED, False)
    assert [(error["step"], error["type"]) for error in printed["cleanup_errors"]] == [("clean-up", "KeyboardInterrupt")]


def test_a_receipt_value_json_cannot_encode_is_written_as_text(tmp_path, capsys):
    host, cfg = FakeHost(), config(tmp_path)
    host.standby = [{"event": 506, "at": datetime(2026, 12, 6, 12, 0, tzinfo=UTC)}]
    assert harness.run(cfg, host) == 0
    printed = json.loads(capsys.readouterr().out.split("RECEIPT: ", 1)[1])
    assert printed == receipt(cfg)
    assert printed["standby_events"] == [{"event": 506, "at": "2026-12-06 12:00:00+00:00"}]


@pytest.mark.skipif(sys.platform != "win32", reason="suspended starts and job objects are Windows-only")
@pytest.mark.parametrize("failure", ["resume refused", "Ctrl+C while joining the job"])
def test_a_test_process_whose_start_fails_is_stopped_not_left_behind(tmp_path, monkeypatch, failure):
    psutil = pytest.importorskip("psutil")
    started, real_popen = [], harness.subprocess.Popen

    def popen(*args, **kwargs):
        started.append(real_popen(*args, **kwargs))
        return started[-1]

    def refuse(self):
        raise psutil.AccessDenied(self.pid)

    def interrupt(self, handle):
        raise KeyboardInterrupt

    monkeypatch.setattr(harness.subprocess, "Popen", popen)
    if failure == "resume refused":
        monkeypatch.setattr(psutil.Process, "resume", refuse)
    else:
        monkeypatch.setattr(harness._Job, "assign", interrupt)
    try:
        with pytest.raises((psutil.AccessDenied, KeyboardInterrupt)):
            harness.PortableHost(tmp_path).spawn([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path,
                                                 dict(os.environ), tmp_path/"out.log", tmp_path/"err.log")
        assert len(started) == 1 and started[0].poll() is not None  # stopped: neither suspended nor running
    finally:
        for process in started:  # never leave a test's own child behind, whatever the result
            if process.poll() is None:
                process.kill()
                process.wait(timeout=30)


def test_processes_the_tests_left_running_are_stopped_before_the_scrub(tmp_path):
    leaked = f"url postgresql://medtwin_test:{SECRET}@127.0.0.1\n"
    host, cfg = FakeHost(descendants=2, child_output=leaked), config(tmp_path)
    assert harness.run(cfg, host) == 0
    result = receipt(cfg)
    assert host.descendant_kills == [4242] and result["test_descendants_stopped"] == 2
    assert SECRET in host.output_at_descendant_kill  # stopped while the password was still in the evidence
    assert (result["test_process_survived"], result["cleanup_complete"]) == (False, True)


def test_a_descendant_that_survives_its_kill_makes_the_clean_up_incomplete(tmp_path):
    host, cfg = FakeHost(descendants=1, descendant_survivors=1), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_HARNESS_ERROR
    result = receipt(cfg)
    assert (result["test_process_survived"], result["cleanup_complete"]) == (True, False)


@pytest.mark.parametrize("problem", [{"stop_exit": 1}, {"stop_error": RuntimeError("pg_ctl vanished")}, {"left_after_stop": 2}])
def test_passing_tests_followed_by_an_incomplete_shutdown_are_not_a_successful_run(tmp_path, problem):
    host, cfg = FakeHost(**problem), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_HARNESS_ERROR
    result = receipt(cfg)
    assert (result["status"], result["test_exit"], result["cleanup_complete"]) == ("COMPLETED", 0, False)
    assert result["exit_code"] == harness.EXIT_HARNESS_ERROR


def test_a_clean_run_reports_a_complete_cleanup(tmp_path):
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == 0
    result = receipt(cfg)
    assert (result["cleanup_complete"], result["cleanup_errors"], result["exit_code"]) == (True, [], 0)


AWKWARD_SECRET = 'synthetic"pass\\word-6f1c'


def test_a_password_with_quotes_or_backslashes_is_removed_from_the_receipt_the_log_and_the_evidence(tmp_path, caplog, capsys):
    escaped = json.dumps(AWKWARD_SECRET)[1:-1]
    host = FakeHost(secret=AWKWARD_SECRET, prepare_error=RuntimeError(f"cannot connect as {AWKWARD_SECRET}"))
    cfg = config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_HARNESS_ERROR
    printed = capsys.readouterr()
    for text in [*(path.read_text(encoding="utf-8") for path in cfg.evidence_dir.iterdir()), caplog.text, printed.out, printed.err]:
        assert AWKWARD_SECRET not in text and escaped not in text
    assert "cannot connect as ***" in receipt(cfg)["error"]["message"]
    assert "phase identity" in caplog.text


def test_a_json_escaped_password_in_test_output_is_scrubbed(tmp_path):
    escaped = json.dumps(AWKWARD_SECRET)[1:-1]
    host = FakeHost(secret=AWKWARD_SECRET, child_output=f'{{"url": "postgresql://medtwin_test:{escaped}@127.0.0.1"}}\n')
    cfg = config(tmp_path)
    assert harness.run(cfg, host) == 0
    log = (cfg.evidence_dir/"backend-pg.log").read_text(encoding="utf-8")
    assert escaped not in log and AWKWARD_SECRET not in log and "medtwin_test:***@" in log


def test_a_second_runner_is_refused_while_one_holds_the_cluster(tmp_path):
    host, cfg = FakeHost(lock_busy=True), config(tmp_path)
    assert harness.run(cfg, host) == harness.EXIT_REFUSED
    assert receipt(cfg)["error"]["code"] == "ANOTHER_RUNNER_ACTIVE" and host.calls == []


def test_the_runner_holds_the_cluster_from_preflight_until_the_server_is_stopped(tmp_path):
    host, cfg = FakeHost(), config(tmp_path)
    assert harness.run(cfg, host) == 0
    assert host.lock_held_at_stop is True and host.locked is False


def test_the_portable_host_lets_only_one_runner_hold_the_cluster(tmp_path):
    first, second = harness.PortableHost(tmp_path), harness.PortableHost(tmp_path)
    with first.exclusive():
        with pytest.raises(harness.HarnessRefusal) as refused, second.exclusive():
            pass
        assert refused.value.code == "ANOTHER_RUNNER_ACTIVE"
    with second.exclusive():
        pass
