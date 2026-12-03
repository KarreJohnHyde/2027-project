"""GPU guard decisions, nvidia-smi parsing, suspension control, stall detection and cleanup (no GPU needed).

Regressions cover Codex's round-1 (D7a, D7b) and round-2 (R2-G1 to R2-G4) findings."""
import itertools
import json
import subprocess
import sys
import time
from types import SimpleNamespace

import psutil
import pytest

from ml_training import gpu_guard
from ml_training.gpu_guard import FATAL_EVENT_FILE, FATAL_MARKER, StallWatch, Suspension, decide, parse_reading, signal_tree

LIMITS = {"max_temp": 80.0, "resume_temp": 72.0, "max_vram_fraction": 0.75}
MARKER = FATAL_MARKER.decode()


def test_parse_reading_keeps_numbers_and_marks_unavailable_fields():
    assert parse_reading("57, 11.18, 0, 1024, 8151, 180") == {"temp_c": 57.0, "power_w": 11.18, "util_pct": 0.0,
                                                             "vram_used_mib": 1024.0, "vram_total_mib": 8151.0, "sm_mhz": 180.0}
    assert parse_reading("57, [N/A], 0, 1024, 8151, 180")["power_w"] is None
    with pytest.raises(ValueError):
        parse_reading("57, 11")


def test_near_full_vram_stops_the_job_even_when_cool():
    reading = {"temp_c": 54.0, "vram_used_mib": 7900.0, "vram_total_mib": 8151.0}  # the third crash's conditions
    assert decide(reading, paused=False, **LIMITS) == "STOP"


def test_heat_pauses_and_cooling_resumes_with_hysteresis():
    assert decide({"temp_c": 81.0, "vram_used_mib": 2000.0, "vram_total_mib": 8151.0}, paused=False, **LIMITS) == "PAUSE"
    assert decide({"temp_c": 75.0, "vram_used_mib": 2000.0, "vram_total_mib": 8151.0}, paused=True, **LIMITS) == "CONTINUE"
    assert decide({"temp_c": 71.0, "vram_used_mib": 2000.0, "vram_total_mib": 8151.0}, paused=True, **LIMITS) == "RESUME"
    assert decide({"temp_c": 60.0, "vram_used_mib": 2000.0, "vram_total_mib": 8151.0}, paused=False, **LIMITS) == "CONTINUE"


def test_a_missing_reading_keeps_the_current_state():
    # nvidia-smi failed: a running job keeps running, and a heat-paused job stays paused until a cool reading.
    assert decide({}, paused=False, **LIMITS) == "CONTINUE"
    assert decide({}, paused=True, **LIMITS) == "CONTINUE"


# ---- Suspension controller (fake processes model Windows' counted suspensions and refusals) ----

class FakeProcess:
    def __init__(self, pid, children=(), *, refuse_suspend=0, refuse_resume=0, refuse_children=False):
        self.pid, self._children, self.depth, self.gone = pid, list(children), 0, False
        self.refuse_suspend, self.refuse_resume, self.refuse_children = refuse_suspend, refuse_resume, refuse_children

    def create_time(self):
        if self.gone:
            raise psutil.NoSuchProcess(self.pid)
        return 1000.0 + self.pid

    def children(self, recursive=True):
        if self.gone:
            raise psutil.NoSuchProcess(self.pid)
        if self.refuse_children:
            raise psutil.AccessDenied(self.pid)
        return list(self._children)

    def suspend(self):
        if self.gone:
            raise psutil.NoSuchProcess(self.pid)
        if self.refuse_suspend:
            self.refuse_suspend -= 1
            raise psutil.AccessDenied(self.pid)
        self.depth += 1

    def resume(self):
        if self.gone:
            raise psutil.NoSuchProcess(self.pid)
        if self.refuse_resume:
            self.refuse_resume -= 1
            raise psutil.AccessDenied(self.pid)
        self.depth = max(0, self.depth - 1)


STEPS = [("heat", True), ("duty", True), ("heat", False), ("duty", False)]
# Every ordering in which each reason starts before it ends: overlapping and separate pauses alike (6 orderings).
ORDERINGS = [order for order in itertools.permutations(STEPS)
             if order.index(("heat", True)) < order.index(("heat", False)) and order.index(("duty", True)) < order.index(("duty", False))]


@pytest.mark.parametrize("order", ORDERINGS)
def test_any_interleaving_of_pause_reasons_suspends_each_process_at_most_once_and_ends_running(order):
    # Regression (round 1, D7a): overlapping heat and duty pauses must never leave the job suspended.
    child = FakeProcess(2)
    root = FakeProcess(1, [child])
    suspension = Suspension(root)
    for reason, active in order:
        suspension.set(reason, active)
        assert root.depth <= 1 and child.depth <= 1
        assert suspension.suspended == bool(suspension.reasons) == (root.depth == 1 == child.depth)
    assert root.depth == child.depth == 0 and not suspension.suspended


def test_a_refused_resume_stays_suspended_in_the_record_and_is_retried():
    # Regression (round 2, R2-G1): state used to read "running" after a refused resume, and nothing retried it.
    root = FakeProcess(1, refuse_resume=1)
    suspension = Suspension(root)
    suspension.set("heat", True)
    failures = suspension.set("heat", False)
    assert failures and failures[0]["action"] == "resume" and failures[0]["still_suspended"]
    assert suspension.suspended and root.depth == 1  # the record matches the process
    assert suspension.reconcile() == [] and not suspension.suspended and root.depth == 0


def test_a_partially_refused_suspend_retries_only_the_refusing_member():
    child = FakeProcess(2, refuse_suspend=1)
    root = FakeProcess(1, [child])
    suspension = Suspension(root)
    assert [failure["pid"] for failure in suspension.set("duty", True)] == [2]
    assert root.depth == 1 and child.depth == 0
    suspension.reconcile()
    assert root.depth == 1 and child.depth == 1  # the root was not suspended a second time
    suspension.release()
    assert root.depth == child.depth == 0


def test_unknown_process_identity_does_not_create_an_untracked_suspension(monkeypatch):
    root = FakeProcess(1)
    create_time = root.create_time

    def refuse_identity():
        raise psutil.AccessDenied(root.pid)

    monkeypatch.setattr(root, "create_time", refuse_identity)
    suspension = Suspension(root)
    assert suspension.set("heat", True)[0]["action"] == "identify_for_suspend"
    assert root.depth == 0
    monkeypatch.setattr(root, "create_time", create_time)
    assert suspension.reconcile() == []
    assert suspension.reconcile() == [] and root.depth == 1
    assert suspension.release() == [] and root.depth == 0


def test_a_suspended_descendant_is_resumed_after_its_root_exits():
    # Regression (round 2, R2-G2): descendants were rediscovered from the root, so one could vanish while suspended.
    child = FakeProcess(2)
    root = FakeProcess(1, [child])
    suspension = Suspension(root)
    suspension.set("heat", True)
    root.gone = True
    assert suspension.release() == [] and child.depth == 0 and not suspension.suspended


def test_a_refused_child_listing_still_pauses_and_releases_the_root():
    root = FakeProcess(1, refuse_children=True)
    suspension = Suspension(root)
    failures = suspension.set("heat", True)
    assert failures == [{"pid": 1, "action": "list_children", "error": "AccessDenied"}] and root.depth == 1
    suspension.release()
    assert root.depth == 0


HEARTBEAT = "import sys, time\nwhile True:\n    sys.stdout.write('x'); sys.stdout.flush(); time.sleep(0.02)\n"
# Bounds for waiting on a heartbeat that should be writing. They only cap how long a loaded machine may take to start
# or reschedule it; a process that stays suspended never writes again, so a late write cannot hide a frozen job.
HEARTBEAT_START_S = 60.0
HEARTBEAT_RESUME_S = 15.0


def grows(path, within):
    """True as soon as the file grows; False if it does not grow within `within` seconds.

    Counts bytes actually readable: on Windows the directory size reported by stat() for a file another process is
    writing can lag, which made a just-suspended heartbeat look as if it were still advancing."""
    before = len(path.read_bytes())
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        time.sleep(0.02)
        if len(path.read_bytes()) > before:
            return True
    return False


def frozen(path, window=0.5):
    time.sleep(0.1)  # let a write already in flight at the moment of suspension land before the first count
    return not grows(path, window)


def resumed(path):
    # A fixed 0.6 s window failed in a full-suite run on a loaded machine (CI #24 replica, 3 Dec 2026): a resumed
    # process may need longer to be scheduled or paged back in.
    return grows(path, HEARTBEAT_RESUME_S)


@pytest.fixture
def heartbeat(tmp_path):
    log = tmp_path / "heartbeat.txt"
    with log.open("w") as handle:
        child = subprocess.Popen([sys.executable, "-c", HEARTBEAT], stdout=handle)
    process = psutil.Process(child.pid)
    try:
        # Begin only once the writer demonstrably runs. With a venv launcher the writer is a child process; a fixed
        # 0.5 s sleep could end before it existed, so the test suspended the launcher alone and the writer only
        # started after the final resume.
        if not grows(log, HEARTBEAT_START_S):
            pytest.fail(f"The heartbeat process wrote nothing within {HEARTBEAT_START_S:.0f} s")
        yield process, log
    finally:
        for _ in range(3):
            signal_tree(process, "resume") if psutil.pid_exists(child.pid) else None
        signal_tree(process, "kill")  # the launcher and the writer it started
        child.wait()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows suspension counting")
def test_windows_counts_suspensions_so_the_old_pattern_froze_the_job(heartbeat):
    process, log = heartbeat
    signal_tree(process, "suspend")
    signal_tree(process, "suspend")  # duty pause, then a heat pause on top: the round-1 guard's overlap
    signal_tree(process, "resume")
    assert frozen(log)  # one resume is not enough: the job stays frozen
    signal_tree(process, "resume")
    assert resumed(log)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows suspension counting")
def test_the_suspension_controller_never_leaves_a_real_process_frozen(heartbeat):
    process, log = heartbeat
    suspension = Suspension(process)
    suspension.set("duty", True)
    suspension.set("heat", True)
    suspension.reconcile()  # a reconcile while paused must not suspend again
    assert frozen(log)
    suspension.set("heat", False)
    assert frozen(log)  # still paused for duty
    suspension.set("duty", False)
    assert resumed(log)


# ---- StallWatch: explicit fatal-error provenance, opt-in general stall ----

def idle(watch, seconds, *, running=True, util=0.0, step=1.0):
    verdict = None
    for _ in range(int(seconds / step)):
        verdict = watch.observe(running=running, elapsed_s=step, util_pct=util) or verdict
    return verdict


def test_the_trainers_fatal_marker_then_silence_on_an_idle_gpu_ends_the_job(tmp_path):
    log = tmp_path / "job.log"
    log.write_text('{"epoch": 5}\n', encoding="utf-8")
    watch = StallWatch(log, lambda pid: pid == 1, error_grace_s=120)
    assert idle(watch, 300) is None  # quiet without the marker is not a failure (general stall detection is off)
    write_fatal_event(tmp_path)
    assert idle(watch, 119) is None
    assert idle(watch, 2) == "STOP_AFTER_FATAL_ERROR"


def write_fatal_event(directory):
    (directory / FATAL_EVENT_FILE).write_text(
        json.dumps({"event": MARKER, "pid": 1, "error": "AcceleratorError"}), encoding="utf-8"
    )


def test_a_handled_traceback_followed_by_a_quiet_phase_is_not_a_failure(tmp_path):
    # Regression (round 2, R2-G4): any traceback followed by 120 quiet seconds used to end a healthy job.
    log = tmp_path / "job.log"
    log.write_text(f"Traceback (most recent call last):\n{MARKER} pid=1 error=RuntimeError\n", encoding="utf-8")
    watch = StallWatch(log, lambda pid: pid == 1, error_grace_s=120)
    assert idle(watch, 3600) is None


def test_only_a_complete_structured_fatal_event_is_accepted(tmp_path):
    log = tmp_path / "job.log"
    log.write_text("", encoding="utf-8")
    (tmp_path / FATAL_EVENT_FILE).write_text('{"event":', encoding="utf-8")
    watch = StallWatch(log, lambda pid: pid == 1, error_grace_s=5)
    assert idle(watch, 10) is None
    (tmp_path / FATAL_EVENT_FILE).write_text(
        json.dumps({"event": MARKER, "pid": 55, "error": "RuntimeError"}), encoding="utf-8"
    )
    assert idle(watch, 10) is None
    write_fatal_event(tmp_path)
    assert idle(watch, 6) == "STOP_AFTER_FATAL_ERROR"


def test_pauses_busy_or_unknown_readings_and_new_output_never_count_as_quiet(tmp_path):
    log = tmp_path / "job.log"
    log.write_text("", encoding="utf-8")
    write_fatal_event(tmp_path)
    watch = StallWatch(log, lambda pid: pid == 1, error_grace_s=10)
    assert idle(watch, 60, running=False) is None  # suspended: not running time
    assert idle(watch, 60, util=40.0) is None  # GPU busy: still working
    assert idle(watch, 60, util=None) is None  # nvidia-smi failed: unknown counts as busy
    assert idle(watch, 9) is None
    watch.observe(running=True, elapsed_s=1, util_pct=30.0)  # one busy reading restarts the count
    assert idle(watch, 9) is None
    assert idle(watch, 2) == "STOP_AFTER_FATAL_ERROR"


def test_general_stall_detection_is_opt_in(tmp_path):
    log = tmp_path / "job.log"
    log.write_text('{"epoch": 1}\n', encoding="utf-8")
    assert idle(StallWatch(log, lambda pid: pid == 1, stall_s=0), 10_000) is None
    watch = StallWatch(log, lambda pid: pid == 1, stall_s=600)
    assert idle(watch, 599) is None
    assert idle(watch, 2) == "STOP_STALLED"


# ---- the guard loop end to end (real child process; mocked GPU readings; fake clock where timing matters) ----

IDLE_GPU = {"temp_c": 50.0, "power_w": 10.0, "util_pct": 0.0, "vram_used_mib": 1800.0, "vram_total_mib": 8151.0, "sm_mhz": 300.0}
MARKER_THEN_HANG = (
    "import os, time\nfrom ml_training.process_exit import FATAL_EVENT_ENV, write_fatal_event\n"
    "write_fatal_event(RuntimeError(), os.environ.pop(FATAL_EVENT_ENV))\ntime.sleep(120)\n"
)


def guard(tmp_path, *extra):
    session = tmp_path / "session"
    return session, ["--session", str(session), *extra]


def test_the_guard_ends_a_trainer_that_declared_a_fatal_error_but_did_not_exit(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu_guard, "read_gpu", lambda: dict(IDLE_GPU))
    session, args = guard(tmp_path, "--interval", "0.05", "--error-grace", "0.5")
    code = gpu_guard.main(args + ["--", sys.executable, "-c", MARKER_THEN_HANG])
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert code == 1 and record["status"] == "STOPPED_AFTER_FATAL_ERROR"
    assert [event["event"] for event in record["events"]] == ["STOP_AFTER_FATAL_ERROR"] and record["exit_code"] is not None


def test_the_guard_leaves_a_trainer_that_keeps_working_after_a_handled_traceback(tmp_path, monkeypatch):
    monkeypatch.setattr(gpu_guard, "read_gpu", lambda: dict(IDLE_GPU))
    session, args = guard(tmp_path, "--interval", "0.05", "--error-grace", "0.5")
    working = ("import time\nprint('Traceback (most recent call last):', flush=True)\n"
               "for epoch in range(30):\n    print(epoch, flush=True)\n    time.sleep(0.05)\n")
    code = gpu_guard.main(args + ["--", sys.executable, "-c", working])
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert code == 0 and record["status"] == "EXITED" and record["exit_code"] == 0 and record["events"] == []


class FakeClock:
    """Each guard sleep advances 200 s of guard time. The first sleep also waits, in real time, until the child's
    fatal marker is in the job log, so which tick sees the marker never depends on how fast the child starts."""

    def __init__(self, log):
        self.now, self.log, self.waited = 0.0, log, False

    def monotonic(self):
        return self.now

    def sleep(self, _seconds):
        if not self.waited:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not self.log.with_name(FATAL_EVENT_FILE).exists():
                time.sleep(0.05)
            self.waited = True
        self.now += 200.0


def run_with_readings(tmp_path, monkeypatch, readings):
    """readings: (temperature, utilisation) per tick; later ticks are cool and idle."""
    sequence = iter(readings)
    session, args = guard(tmp_path, "--max-temp", "80", "--resume-temp", "70", "--error-grace", "120")
    monkeypatch.setattr(gpu_guard, "time", FakeClock(session / "job.log"))

    def read():
        temp, util, *delay = next(sequence, (40.0, 0.0))
        if delay:
            gpu_guard.time.now += delay[0]
        return {**IDLE_GPU, "temp_c": temp, "util_pct": util}

    monkeypatch.setattr(gpu_guard, "read_gpu", read)
    gpu_guard.main(args + ["--", sys.executable, "-c", MARKER_THEN_HANG])
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    [stop] = [event for event in record["events"] if event["event"] == "STOP_AFTER_FATAL_ERROR"]
    return record, stop


def test_time_spent_suspended_is_never_charged_as_running_time(tmp_path, monkeypatch):
    # Regression (round 2, R2-G3): on the tick a pause ended, the whole paused interval was charged as running time.
    # Ticks 200 s apart: 50 C busy (the child prints its marker before any pause); 95 C pause, marker seen; 94 C still
    # paused; 60 C resume after 200 s suspended; 59 C after 200 s running. With the defect the resume tick charged the
    # suspended interval and stopped at 60 C; correctly, the first chargeable interval ends at 59 C.
    record, stop = run_with_readings(tmp_path, monkeypatch, [(50.0, 60.0), (95.0, 60.0), (94.0, 0.0), (60.0, 0.0), (59.0, 0.0)])
    assert [event["event"] for event in record["events"]][:2] == ["PAUSE_TEMPERATURE", "RESUME_TEMPERATURE"]
    assert stop["reading"]["temp_c"] == 59.0


def test_time_spent_running_is_charged_even_on_the_tick_a_pause_begins(tmp_path, monkeypatch):
    # The other direction: the busy readings keep the count at zero until the third tick, whose interval was spent
    # running and quiet (200 s, above the 120 s grace) and is charged although that tick also pauses the job.
    record, stop = run_with_readings(tmp_path, monkeypatch, [(50.0, 60.0), (51.0, 60.0), (95.0, 0.0), (94.0, 0.0)])
    assert stop["reading"]["temp_c"] == 95.0


def test_an_interrupted_guard_ends_and_reaps_its_job_and_records_why(tmp_path, monkeypatch):
    # Regression (round 1, D7b): an interruption after a heat suspension used to leave the job suspended.
    readings = iter([{**IDLE_GPU, "temp_c": 95.0}])

    def read():
        try:
            return dict(next(readings))
        except StopIteration:
            raise KeyboardInterrupt from None

    monkeypatch.setattr(gpu_guard, "read_gpu", read)
    session, args = guard(tmp_path, "--interval", "0.05", "--max-temp", "80")
    with pytest.raises(KeyboardInterrupt):
        gpu_guard.main(args + ["--", sys.executable, "-c", "import time; time.sleep(120)"])
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert record["status"] == "GUARD_INTERRUPTED"
    assert [event["event"] for event in record["events"]] == ["PAUSE_TEMPERATURE", "GUARD_INTERRUPTED"]
    assert record["exit_code"] is not None  # terminated and reaped, not left suspended


def test_a_cleanup_failure_neither_skips_later_stages_nor_replaces_the_original_fault(tmp_path, monkeypatch):
    # Regression (round 2, R2-G2): an exception in release() aborted terminate and reap and replaced the interruption.
    readings = iter([{**IDLE_GPU, "temp_c": 95.0}])

    def read():
        try:
            return dict(next(readings))
        except StopIteration:
            raise KeyboardInterrupt from None

    def broken_release(self):
        raise RuntimeError("resume refused while cleaning up")

    monkeypatch.setattr(gpu_guard, "read_gpu", read)
    monkeypatch.setattr(gpu_guard.Suspension, "release", broken_release)
    session, args = guard(tmp_path, "--interval", "0.05", "--max-temp", "80")
    with pytest.raises(KeyboardInterrupt):  # the original fault, not the cleanup error
        gpu_guard.main(args + ["--", sys.executable, "-c", "import time; time.sleep(120)"])
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert record["status"] == "GUARD_INTERRUPTED" and record["exit_code"] is not None  # still terminated and reaped
    assert [failure["stage"] for failure in record["cleanup_failures"]] == ["release"]


def test_a_setup_failure_after_spawn_still_reaps_the_child(tmp_path, monkeypatch):
    # Regression (round 2, R2-G2): setup used to sit outside the protected block, so the child was never waited for.
    calls = SimpleNamespace(count=0)

    class FlakyProcess(psutil.Process):  # a real subclass, so psutil's own isinstance checks keep working
        def __init__(self, pid=None):
            calls.count += 1
            if calls.count == 1:
                raise psutil.NoSuchProcess(pid)
            super().__init__(pid)

    monkeypatch.setattr(gpu_guard.psutil, "Process", FlakyProcess)
    monkeypatch.setattr(gpu_guard, "read_gpu", lambda: dict(IDLE_GPU))
    session, args = guard(tmp_path, "--interval", "0.05")
    started = time.monotonic()
    with pytest.raises(psutil.NoSuchProcess):
        gpu_guard.main(args + ["--", sys.executable, "-c", "import time; time.sleep(120)"])
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert record["status"] == "GUARD_INTERRUPTED" and "cleanup_failures" not in record
    assert record["exit_code"] not in (None, 0)  # terminated by the guard, not left to finish its 120 s sleep
    assert time.monotonic() - started < 60


def test_a_slow_cooling_read_does_not_charge_its_paused_time(tmp_path, monkeypatch):
    _, stop = run_with_readings(tmp_path, monkeypatch, [(50.0, 60.0), (95.0, 60.0), (60.0, 0.0, 9.0), (59.0, 0.0)])
    assert stop["reading"]["temp_c"] == 59.0
    assert stop["quiet_running_seconds"] == 200.0


def test_a_slow_heating_read_counts_running_time_before_the_pause(tmp_path, monkeypatch):
    _, stop = run_with_readings(tmp_path, monkeypatch, [(50.0, 60.0), (51.0, 60.0), (95.0, 0.0, 9.0)])
    assert stop["reading"]["temp_c"] == 95.0
    assert stop["quiet_running_seconds"] == 209.0


@pytest.mark.parametrize("fatal", [False, True])
def test_root_exit_cleans_up_a_real_descendant(tmp_path, monkeypatch, fatal):
    monkeypatch.setattr(gpu_guard, "read_gpu", lambda: dict(IDLE_GPU))
    session, args = guard(tmp_path, "--interval", "0.05")
    worker_pid = tmp_path / "worker-pid"
    worker = (
        "import os, time\nfrom pathlib import Path\n"
        f"Path({str(worker_pid)!r}).write_text(str(os.getpid()))\ntime.sleep(120)\n"
    )
    root = (
        "import subprocess, sys, time\nfrom pathlib import Path\n"
        f"subprocess.Popen([sys.executable, '-c', {worker!r}])\n"
        f"while not Path({str(worker_pid)!r}).exists(): time.sleep(.01)\n"
    )
    if fatal:
        root += "from ml_training.process_exit import run\ndef fail(): raise RuntimeError('synthetic')\nrun(fail)\n"
    assert gpu_guard.main(args + ["--", sys.executable, "-c", root]) == int(fatal)
    pid = int(worker_pid.read_text())
    try:
        process = psutil.Process(pid)
        assert process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        pass
    finally:
        try:
            if psutil.Process(pid).status() != psutil.STATUS_ZOMBIE:
                psutil.Process(pid).kill()
        except psutil.NoSuchProcess:
            pass
    record = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert record["exit_code"] == int(fatal) and "cleanup_failures" not in record
