"""Run backend tests against the owner-approved portable PostgreSQL 16.16 cluster and always keep the evidence.

Maintained successor of docs/implementation/postgres-portable-2026-11-28/run_pg_portable.ps1, which stays unchanged
as part of its dated evidence. The rules are the same: loopback only, a dedicated port and test role, synthetic data
only, never a service, a run-specific database marker checked before any test, admission only with at least 6 GiB
available after start, and the server stopped at the end. In addition this runner:

* creates the evidence directory before anything else, so a refusal or crash is recorded instead of hidden;
* writes a receipt with the phase reached, the error code, message and (for unexpected errors) traceback;
* records the exit codes of pg_ctl start and stop and of the test process, and keeps its output in files;
* stops the test process tree and the server when it is interrupted, running every clean-up step even if one fails;
* exits with the test process's code only when the clean-up is complete; passing tests followed by a failed stop,
  a server process left running or unfinished evidence exit 11;
* holds a lock on the cluster from preflight until the server is stopped, so a second runner is refused;
* replaces the test password (as is, URL-encoded or JSON-escaped) with *** in every evidence file, the receipt and
  its own log output;
* runs tests from any checkout (--repository-root), so candidate reruns need no edited copy of the harness.

A hard kill of this process (for example taskkill /F) skips the clean-up; then stop the cluster with pg_ctl.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, quote_plus

HARNESS = "scripts/portable_postgres_run.py v1"
MINIMUM_AVAILABLE_GIB = 6.0
EXIT_REFUSED, EXIT_HARNESS_ERROR, EXIT_INTERRUPTED = 10, 11, 130
DATABASE = "medtwin_acceptance"
ROLE = "medtwin_test"
MEMORY_MEASURE = "psutil.virtual_memory().available"
REPOSITORY = Path(__file__).resolve().parents[1]
LOG = logging.getLogger("portable_postgres_run")


class HarnessRefusal(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code, self.message = code, message or code


@dataclass(frozen=True)
class RunConfig:
    evidence_dir: Path
    repository_root: Path
    python: Path
    port: int = 55432
    tests: tuple[str, ...] = ()
    candidate: str | None = None
    minimum_available_gib: float = MINIMUM_AVAILABLE_GIB
    settle_seconds: float = 5.0
    sample_seconds: float = 30.0
    keep_awake: bool = True


def test_command(cfg: RunConfig, run_id: str, data_dir: Path) -> tuple[list[str], Path, dict[str, str]]:
    junit = cfg.evidence_dir/"junit-backend-pg.xml"
    if cfg.candidate:
        argv = [str(cfg.python), "-m", "scripts.private_validation_run", "backend", "--candidate", cfg.candidate,
                "--junit", str(junit)]
        return argv, cfg.repository_root, {"MEDTWIN_PRIVATE_PG_RUN_ID": run_id, "MEDTWIN_PRIVATE_PG_DATA_DIR": str(data_dir)}
    argv = [str(cfg.python), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rs", f"--junitxml={junit}", *cfg.tests]
    return argv, cfg.repository_root/"backend", {}


def _validate(cfg: RunConfig) -> None:
    if not cfg.minimum_available_gib >= MINIMUM_AVAILABLE_GIB:
        raise HarnessRefusal("MINIMUM_BELOW_FLOOR", f"admission needs at least {MINIMUM_AVAILABLE_GIB} GiB; "
                                                     f"{cfg.minimum_available_gib} was requested")
    if not 1024 <= cfg.port <= 65535:
        raise HarnessRefusal("PORT_OUT_OF_RANGE", str(cfg.port))
    if cfg.candidate is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", cfg.candidate):
            raise HarnessRefusal("CANDIDATE_REQUIRES_FULL_SHA", "a candidate run names a full 40-character commit")
        if cfg.tests:
            raise HarnessRefusal("CANDIDATE_REQUIRES_FULL_SUITE", "a candidate run cannot be narrowed to named tests")


def _secret_forms(secret: str | None) -> list[str]:
    """Every form in which the test password can reach evidence: as is, URL-encoded (as in the test URL) and
    JSON-escaped (as in a JSON log line or a receipt). Longest first, so no form is left half replaced."""
    if not secret:
        return []
    forms = {secret, quote(secret, safe=""), quote_plus(secret, safe=""),
             json.dumps(secret)[1:-1], json.dumps(secret, ensure_ascii=False)[1:-1]}
    return sorted(forms, key=len, reverse=True)


def _redact(text: str, secret: str | None) -> str:
    for form in _secret_forms(secret):
        text = text.replace(form, "***")
    return text


def _redacted(value, secret: str | None):
    """A copy of a receipt value with the password removed from every string, before anything is serialized."""
    if isinstance(value, str):
        return _redact(value, secret)
    if isinstance(value, dict):
        return {key: _redacted(item, secret) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redacted(item, secret) for item in value]
    return value


def _write_receipt(path: Path, text: str) -> None:
    """Write through a partial file and rename it, so a write that fails never leaves a receipt behind."""
    partial = path.with_name(path.name + ".partial")
    try:
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, path)
    except BaseException:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        raise


def _defer_interrupts(deferred: list[int]):
    """Record every Ctrl+C during the clean-up and never raise it, so no step, and nothing between steps, is cut
    short. Each step has its own time limit. Ctrl+Break still ends the runner at once, with no clean-up or receipt."""
    def handler(signum, frame):
        deferred.append(signum)
    try:
        return True, signal.signal(signal.SIGINT, handler)
    except ValueError:  # not the main thread: each step still records an interrupt
        return False, None


def _restore_interrupts(installed) -> None:
    done, previous = installed
    if done:
        signal.signal(signal.SIGINT, previous if previous is not None else signal.default_int_handler)


def _scrub(directory: Path, secret: str, unscrubbed: list[str] | None = None, changed: list[str] | None = None) -> list[str]:
    """Replace the password in every evidence file. A file that cannot be read or rewritten, or whose scrub is
    interrupted, is listed in unscrubbed and the remaining files are still scrubbed; an interrupt is raised again
    once every file has been tried."""
    needles = [form.encode("utf-8") for form in _secret_forms(secret)]
    changed = [] if changed is None else changed
    interrupted = None
    for path in sorted(directory.rglob("*")):
        name = path.relative_to(directory).as_posix()
        try:
            if not path.is_file():
                continue
            data = path.read_bytes()
            cleaned = data
            for needle in needles:
                cleaned = cleaned.replace(needle, b"***")
            if cleaned != data:
                path.write_bytes(cleaned)
                changed.append(name)
        except (OSError, KeyboardInterrupt) as error:
            if unscrubbed is not None:
                unscrubbed.append(name)
            if isinstance(error, KeyboardInterrupt):
                interrupted = error
    if interrupted is not None:
        raise interrupted
    return changed


def _last_line(path: Path) -> str | None:
    if not path.is_file():
        return None
    lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
    return lines[-1] if lines else None


class _Sampler:
    def __init__(self, host, path: Path, seconds: float):
        self.host, self.path, self.seconds = host, path, seconds
        self.stop_event, self.thread = threading.Event(), None

    def _sample(self):
        row = f"{datetime.now():%H:%M:%S},{self.host.available_gib()},{self.host.postgres_working_set_mb()}\n"
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(row)

    def _loop(self):
        while not self.stop_event.wait(self.seconds):
            self._sample()

    def start(self):
        self.path.write_text("time,available_gib,postgres_mb\n", encoding="utf-8")
        self._sample()
        self.thread = threading.Thread(target=self._loop, name="portable-pg-memory", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=60)


def run(cfg: RunConfig, host) -> int:
    run_id = str(uuid.uuid4())
    evidence = cfg.evidence_dir
    started = datetime.now().astimezone()
    receipt: dict = {"run_id": run_id, "harness": HARNESS, "started": started.isoformat(), "kept_awake": False,
                     "status": None, "phase": "request", "error": None, "mode": "candidate" if cfg.candidate else "tests",
                     "candidate": cfg.candidate, "tests": list(cfg.tests), "repository_root": str(cfg.repository_root),
                     "evidence_directory": str(evidence), "port": cfg.port, "memory_measure": MEMORY_MEASURE,
                     "minimum_available_gib": cfg.minimum_available_gib}
    if evidence.exists() and any(evidence.iterdir()):
        # Earlier evidence is never overwritten or mixed with another run's files.
        receipt.update(status="REFUSED", error={"code": "EVIDENCE_DIRECTORY_NOT_FRESH", "message": str(evidence)})
        print("RECEIPT: " + json.dumps(receipt))
        return EXIT_REFUSED
    try:
        evidence.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"EVIDENCE_DIRECTORY_UNAVAILABLE {evidence}: {error}", file=sys.stderr)
        return EXIT_HARNESS_ERROR

    result, secret, start_attempted, process, sampler = EXIT_HARNESS_ERROR, None, False, None, None
    stdout_path, stderr_path = evidence/"backend-pg.log", evidence/"backend-pg.err"
    cluster = contextlib.ExitStack()
    try:
        _validate(cfg)
        receipt["phase"] = "preflight"
        # Held until the server is stopped, so a second runner cannot pass preflight and start or stop this cluster.
        cluster.enter_context(host.exclusive())
        if not host.on_mains():
            raise HarnessRefusal("NOT_ON_MAINS", "the machine is not on mains power")
        if host.port_in_use(cfg.port):
            raise HarnessRefusal("PORT_IN_USE", f"127.0.0.1:{cfg.port} already accepts connections")
        if host.portable_postgres_count():
            raise HarnessRefusal("PORTABLE_POSTGRES_ALREADY_RUNNING", "stop the running portable cluster first")
        secret = host.secret()
        receipt["available_gib_before_start"] = host.available_gib()

        receipt["phase"] = "start"
        start_attempted = True
        receipt["pg_ctl_start_exit"] = host.start_server(cfg.port, evidence)
        if receipt["pg_ctl_start_exit"] != 0:
            raise HarnessRefusal("PG_START_FAILED", f"pg_ctl start exited {receipt['pg_ctl_start_exit']}")

        receipt["phase"] = "identity"
        receipt.update(host.prepare_database(cfg.port, run_id, secret))
        receipt["url_identity_verified"] = True

        receipt["phase"] = "admission"
        time.sleep(cfg.settle_seconds)
        receipt["available_gib_after_start"] = available = host.available_gib()
        receipt["postgres_working_set_mb_after_start"] = host.postgres_working_set_mb()
        if available < cfg.minimum_available_gib:
            raise HarnessRefusal("ADMISSION_REFUSED", f"available {available} GiB < {cfg.minimum_available_gib}")

        receipt["phase"] = "tests"
        sampler = _Sampler(host, evidence/"pg-portable-memory.csv", cfg.sample_seconds)
        sampler.start()
        argv, cwd, extra = test_command(cfg, run_id, host.data_directory)
        env = {key: value for key, value in os.environ.items() if key != "PGPASSWORD"}
        env.update(extra, CUDA_VISIBLE_DEVICES="-1",
                   MEDTWIN_TEST_POSTGRES_URL=f"postgresql+psycopg://{ROLE}:{quote(secret, safe='')}@127.0.0.1:{cfg.port}/{DATABASE}")
        receipt["test_command"] = argv[1:]
        receipt["test_working_directory"] = str(cwd)
        # Standby suspends every process while wall-clock budgets keep running, so a test's own timeout can expire.
        with host.keep_awake() if cfg.keep_awake else contextlib.nullcontext():
            receipt["kept_awake"] = cfg.keep_awake
            process = host.spawn(argv, cwd, env, stdout_path, stderr_path)
            receipt["test_exit"] = result = process.wait()
        receipt["status"] = "COMPLETED"
    except KeyboardInterrupt:
        receipt.update(status="INTERRUPTED", error={"code": "INTERRUPTED", "message": "stopped by the operator"})
        result = EXIT_INTERRUPTED
    except HarnessRefusal as refusal:
        receipt.update(status="REFUSED", error={"code": refusal.code, "message": refusal.message})
        result = EXIT_REFUSED
    except Exception as error:  # noqa: BLE001 - any error is recorded; the original is kept, not a later clean-up error
        # Never LOG.exception: an exception message can carry the password, and stderr cannot be scrubbed afterwards.
        LOG.error("Unexpected runner error in phase %s: %s\n%s", receipt["phase"],
                  _redact(f"{type(error).__name__}: {error}", secret), _redact(traceback.format_exc(), secret))
        receipt.update(status="FAILED", error={"code": "HARNESS_ERROR", "type": type(error).__name__,
                                               "message": str(error), "traceback": traceback.format_exc()})
        result = EXIT_HARNESS_ERROR
    finally:
        # Every step runs whatever happened before it; a failure is recorded beside, never instead of, the outcome.
        cleanup_errors: list[dict] = []
        deferred: list[int] = []
        interrupts = _defer_interrupts(deferred)
        try:

            def attempt(step, action):
                # A Ctrl+C is only recorded here. An interrupt raised anyway (outside the main thread, where the handler
                # cannot be installed) is recorded like an error, so the server is still stopped, the lock released,
                # the evidence scrubbed and the receipt written.
                try:
                    return action()
                except (Exception, KeyboardInterrupt) as error:  # noqa: BLE001 - recorded, and the remaining steps still run
                    cleanup_errors.append({"step": step, "type": type(error).__name__, "message": str(error)})
                    LOG.error("Clean-up step %s failed: %s", step, _redact(f"{type(error).__name__}: {error}", secret))
                    return None

            if sampler:
                attempt("stop_memory_sampler", sampler.stop)
            if process is not None:
                receipt["test_process_killed"] = bool(attempt("poll_test_process", lambda: process.poll() is None))
                survived = False
                if receipt["test_process_killed"]:
                    attempt("kill_test_process", lambda: host.kill_tree(process))
                    survived = attempt("poll_killed_test_process", lambda: process.poll() is None) is not False
                # Processes the tests started can outlive the test process and still write to its output files, so they
                # are stopped before the scrub. One that survives, or a search that fails, can still write after it.
                descendants = attempt("stop_test_descendants", lambda: host.kill_descendants(process))
                receipt["test_descendants_stopped"] = descendants["found"] if descendants else None
                receipt["test_process_survived"] = survived or descendants is None or bool(descendants["surviving"])
            if start_attempted:
                receipt["pg_ctl_stop_exit"] = attempt("stop_server", lambda: host.stop_server(evidence))
            receipt["postgres_processes_left"] = attempt("count_postgres_processes", host.portable_postgres_count)
            attempt("release_cluster", cluster.close)
            # A run the machine slept through is recorded with its standby events beside the result; a reviewer treats it
            # as not clean. Standby mainly makes tests time out, so it does not by itself change the exit code.
            standby = attempt("read_standby_events", lambda: host.standby_events(started))
            if standby is not None:
                receipt["standby_events"], receipt["standby_during_run"] = standby, bool(standby)
            unscrubbed: list[str] = []
            scrubbed: list[str] = []
            if secret:
                attempt("scrub_evidence", lambda: _scrub(evidence, secret, unscrubbed, scrubbed))
            receipt["scrubbed_files"], receipt["unscrubbed_files"] = scrubbed, unscrubbed
            if unscrubbed:
                cleanup_errors.append({"step": "scrub_evidence", "type": "UNSCRUBBED_FILES", "message": ", ".join(unscrubbed)})
            receipt["test_tail"] = attempt("read_test_tail", lambda: _last_line(stdout_path))
            receipt["finished"] = datetime.now().astimezone().isoformat()
            interrupt = {"step": "clean-up", "type": "KeyboardInterrupt",
                         "message": "Ctrl+C during the clean-up; it was recorded and no step was cut short"}

            def finalise() -> str:
                nonlocal result
                if deferred and interrupt not in cleanup_errors:
                    cleanup_errors.append(interrupt)
                shutdown_incomplete = start_attempted and (receipt["pg_ctl_stop_exit"] != 0 or receipt["postgres_processes_left"] != 0)
                receipt["cleanup_complete"] = not (cleanup_errors or shutdown_incomplete or receipt.get("test_process_survived"))
                receipt["cleanup_errors"] = cleanup_errors
                if result == 0 and any(error["type"] == "KeyboardInterrupt" for error in cleanup_errors):
                    result = EXIT_INTERRUPTED
                elif result == 0 and not receipt["cleanup_complete"]:
                    result = EXIT_HARNESS_ERROR  # passing tests do not make a run left unfinished a success
                receipt["exit_code"] = result
                # A value JSON cannot encode is written as its text, so the receipt is never lost to it.
                return _redact(json.dumps(_redacted(receipt, secret), indent=2, default=str), secret)

            # The receipt is prepared and written again when a Ctrl+C arrives meanwhile, so the file and the printed
            # copy record it. A failure while the receipt is prepared is recorded, and the receipt prepared again.
            for _ in range(5):
                presses = len(deferred)
                text = attempt("prepare_receipt", finalise)
                if text is None:
                    text = finalise()
                if attempt("write_receipt", lambda text=text: _write_receipt(evidence/f"pg-portable-receipt-{run_id[:8]}.json", text)) is None \
                        and cleanup_errors and cleanup_errors[-1]["step"] == "write_receipt":
                    text = finalise()  # the printed receipt then says that the receipt file was not written
                if len(deferred) == presses:
                    break
            print("RECEIPT: " + json.dumps(json.loads(text)))
        finally:
            _restore_interrupts(interrupts)
    return result


_CREATE_SUSPENDED = 0x00000004


class _Job:
    """A Windows job object. A process in a job passes it to every process it starts."""

    _PROCESS_ID_LIST = 3  # JobObjectBasicProcessIdList

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._ctypes, self._wintypes = ctypes, wintypes
        self._kernel32 = kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                       ctypes.POINTER(wintypes.DWORD)]
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self.handle = kernel32.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def _check(self, ok) -> None:
        if not ok:
            raise self._ctypes.WinError(self._ctypes.get_last_error())

    def assign(self, process_handle: int) -> None:
        self._check(self._kernel32.AssignProcessToJobObject(self.handle, process_handle))

    def pids(self) -> list[int]:
        ctypes, wintypes = self._ctypes, self._wintypes

        class ProcessIdList(ctypes.Structure):
            _fields_ = [("assigned", wintypes.DWORD), ("listed", wintypes.DWORD), ("ids", ctypes.c_size_t * 4096)]  # noqa: RUF012 - ctypes reads it once, when the class is made

        info = ProcessIdList()
        self._check(self._kernel32.QueryInformationJobObject(self.handle, self._PROCESS_ID_LIST, ctypes.byref(info),
                                                             ctypes.sizeof(info), None))
        return [int(pid) for pid in info.ids[:info.listed]]

    def terminate(self) -> None:
        self._check(self._kernel32.TerminateJobObject(self.handle, 1))


class _Child:
    """Wait in short steps so Ctrl+C reaches the runner while the tests run."""

    def __init__(self, popen, job=None):
        self.popen, self.pid, self.job = popen, popen.pid, job

    def wait(self):
        while True:
            try:
                return self.popen.wait(timeout=1)
            except subprocess.TimeoutExpired:
                continue

    def poll(self):
        return self.popen.poll()


class _ExecutionStateRequest:
    """Ask Windows to keep the system and display on while the tests run. The request belongs to this thread and
    ends when it is cleared or the process exits; no power setting is changed."""
    CONTINUOUS, SYSTEM_REQUIRED, DISPLAY_REQUIRED = 0x80000000, 0x00000001, 0x00000002

    @staticmethod
    def _set(flags):
        import ctypes
        function = ctypes.windll.kernel32.SetThreadExecutionState
        function.argtypes, function.restype = [ctypes.c_uint32], ctypes.c_uint32
        return function(flags)

    def __enter__(self):
        if sys.platform == "win32" and not self._set(self.CONTINUOUS | self.SYSTEM_REQUIRED | self.DISPLAY_REQUIRED):
            raise HarnessRefusal("KEEP_AWAKE_UNAVAILABLE", "Windows refused the keep-awake request")
        return self

    def __exit__(self, *exc):
        if sys.platform == "win32":
            self._set(self.CONTINUOUS)
        return False


class _ClusterLock:
    """One runner at a time per portable cluster: an exclusive, non-blocking lock on <root>/runner.lock. The operating
    system releases it when the runner exits, however it exits, so it never goes stale."""

    def __init__(self, path: Path):
        self.path, self.handle = path, None

    def __enter__(self):
        if not self.path.parent.is_dir():
            raise HarnessRefusal("PORTABLE_POSTGRES_MISSING", f"missing {self.path.parent}")
        handle = open(self.path, "a+b")
        try:
            handle.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise HarnessRefusal("ANOTHER_RUNNER_ACTIVE", "another runner holds this portable cluster") from None
        self.handle = handle
        return self

    def __exit__(self, *exc):
        try:
            if sys.platform == "win32":
                import msvcrt
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.handle.close()  # closing the file also ends the lock
        return False


STANDBY_EVENTS = {"506": "ENTERED_STANDBY", "507": "EXITED_STANDBY"}


class PortableHost:
    """The owner-approved portable PostgreSQL 16.16 under .cache/portable-pg16 (bin, data, secret/pwfile)."""

    def keep_awake(self):
        return _ExecutionStateRequest()

    def exclusive(self):
        return _ClusterLock(self.root/"runner.lock")

    def standby_events(self, since):
        """Kernel-Power 506/507 (Modern Standby entered/exited) in the System log since the run started."""
        if sys.platform != "win32":
            return []
        stamp = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        query = ("*[System[Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=506 or EventID=507) "
                 f"and TimeCreated[@SystemTime>='{stamp}']]]")
        completed = subprocess.run(["wevtutil", "qe", "System", f"/q:{query}", "/f:xml", "/rd:false"], check=False,
                                   capture_output=True, text=True, timeout=60)
        if completed.returncode != 0:
            raise RuntimeError(f"wevtutil exited {completed.returncode}")
        events = []
        for chunk in completed.stdout.split("</Event>"):
            event_id = re.search(r"<EventID[^>]*>(\d+)</EventID>", chunk)
            created = re.search(r"SystemTime=['\"]([^'\"]+)['\"]", chunk)
            if event_id and created and event_id.group(1) in STANDBY_EVENTS:
                events.append({"time": created.group(1), "event": STANDBY_EVENTS[event_id.group(1)]})
        return events

    def __init__(self, root: Path):
        self.root, self.bin, self.data_directory = root, root/"dist"/"pgsql"/"bin", root/"data"

    def _postgres(self):
        import psutil
        found = []
        for process in psutil.process_iter(["name", "exe", "cmdline"]):
            info = process.info
            if (info["name"] or "").lower() not in {"postgres.exe", "postgres"}:
                continue
            exe, cmdline = info["exe"] or "", " ".join(info["cmdline"] or [])
            if exe.lower().startswith(str(self.bin).lower()) or str(self.data_directory).lower() in cmdline.lower():
                found.append(process)
        return found

    def on_mains(self):
        import psutil
        battery = psutil.sensors_battery()
        return battery is None or battery.power_plugged is True

    def port_in_use(self, port):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            return False

    def portable_postgres_count(self):
        return len(self._postgres())

    def available_gib(self):
        import psutil
        return round(psutil.virtual_memory().available/1024**3, 2)

    def postgres_working_set_mb(self):
        import psutil
        total = 0
        for process in self._postgres():
            try:
                total += process.memory_info().rss
            except psutil.Error:  # the process ended or cannot be read; it no longer counts
                continue
        return round(total/1024**2)

    def secret(self):
        required = [self.bin/"pg_ctl.exe", self.data_directory/"PG_VERSION", self.root/"secret"/"pwfile"]
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise HarnessRefusal("PORTABLE_POSTGRES_MISSING", "missing " + ", ".join(missing))
        return (self.root/"secret"/"pwfile").read_text(encoding="utf-8").strip()

    def _pg_ctl(self, args, name, log_dir):
        # Output goes to files, never a pipe: the server inherits pg_ctl's handles and would hold a pipe open.
        with (log_dir/f"pg_ctl_{name}.log").open("wb") as out, (log_dir/f"pg_ctl_{name}.err").open("wb") as err:
            try:
                return subprocess.run([str(self.bin/"pg_ctl.exe"), *args], check=False, stdin=subprocess.DEVNULL,
                                      stdout=out, stderr=err, timeout=120).returncode
            except subprocess.TimeoutExpired:
                raise HarnessRefusal(f"PG_CTL_{name.upper()}_TIMEOUT") from None

    def start_server(self, port, log_dir):
        return self._pg_ctl(["start", "-D", str(self.data_directory), "-l", str(log_dir/"postgres-server.log"),
                             "-w", "-t", "60", "-o", f"-p {port}"], "start", log_dir)

    def stop_server(self, log_dir):
        return self._pg_ctl(["stop", "-D", str(self.data_directory), "-m", "fast", "-w", "-t", "60"], "stop", log_dir)

    def prepare_database(self, port, run_id, password):
        import psycopg
        from psycopg import sql
        from sqlalchemy import create_engine, text
        expected = os.path.normcase(os.path.normpath(str(self.data_directory)))
        with psycopg.connect(host="127.0.0.1", port=port, user=ROLE, password=password, dbname="postgres",
                             autocommit=True, connect_timeout=10) as connection:
            version, directory, server_port, listen, address = connection.execute(
                "SELECT version(), current_setting('data_directory'), current_setting('port'), "
                "current_setting('listen_addresses'), text(inet_server_addr())").fetchone()
            if (not version.startswith("PostgreSQL 16.16") or os.path.normcase(os.path.normpath(directory)) != expected
                    or server_port != str(port) or listen != "127.0.0.1"):
                raise HarnessRefusal("IDENTITY_MISMATCH", "the server is not the portable test cluster on loopback")
            if not connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,)).fetchone():
                connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
            connection.execute(sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(DATABASE), sql.Literal(f"medtwin-synthetic-acceptance {run_id}")))
        # The exact URL the tests receive must reach this run's database before any test runs.
        engine = create_engine(f"postgresql+psycopg://{ROLE}:{quote(password, safe='')}@127.0.0.1:{port}/{DATABASE}")
        try:
            with engine.connect() as connection:
                comment, directory, database = connection.execute(text(
                    "SELECT shobj_description(oid, 'pg_database'), current_setting('data_directory'), current_database() "
                    "FROM pg_database WHERE datname = current_database()")).one()
        finally:
            engine.dispose()
        if (comment != f"medtwin-synthetic-acceptance {run_id}" or database != DATABASE
                or os.path.normcase(os.path.normpath(directory)) != expected):
            raise HarnessRefusal("TEST_URL_DOES_NOT_REACH_THIS_RUN")
        return {"version": version, "listen_addresses": listen, "server_addr": address}

    def spawn(self, argv, cwd, env, stdout_path, stderr_path):
        import psutil
        # The test process starts suspended and joins a job object before it runs, so every process it starts, at any
        # depth and even after its parent exits, is in the job and can be found by the clean-up.
        with Path(stdout_path).open("wb") as out, Path(stderr_path).open("wb") as err:
            popen = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                     creationflags=_CREATE_SUSPENDED)
        job = None
        try:
            try:
                job = _Job()
                job.assign(int(popen._handle))  # the process handle that Popen holds
            except OSError as error:
                LOG.error("The test process could not join a job object: %s", error)
                job = None
            psutil.Process(popen.pid).resume()
        except BaseException:
            # The caller never receives this process, so its clean-up could not stop it: stop it here, with anything
            # it started, before the error or interrupt goes on.
            if job is not None:
                with contextlib.suppress(OSError):
                    job.terminate()
            with contextlib.suppress(OSError):
                popen.kill()
            popen.wait(timeout=60)
            raise
        return _Child(popen, job)

    def kill_descendants(self, process):
        """Stop every process still running in the test process's job, apart from the test process itself."""
        if process.job is None:
            raise RuntimeError("TEST_PROCESS_NOT_IN_A_JOB: processes the tests started cannot be found")
        found = [pid for pid in process.job.pids() if pid != process.pid]
        if found:
            process.job.terminate()
        deadline = time.monotonic() + 30
        while True:
            surviving = [pid for pid in process.job.pids() if pid in found]
            if not surviving or time.monotonic() > deadline:
                return {"found": len(found), "surviving": len(surviving)}
            time.sleep(0.2)

    def kill_tree(self, process):
        import psutil
        try:
            children = psutil.Process(process.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        for child in children:
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
        process.popen.kill()
        process.popen.wait(timeout=60)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("tests", nargs="*", help="test paths or node ids relative to <repository-root>/backend")
    parser.add_argument("--evidence-directory", required=True, type=Path)
    parser.add_argument("--candidate", help="full commit id; runs scripts.private_validation_run backend")
    parser.add_argument("--repository-root", type=Path, default=REPOSITORY)
    parser.add_argument("--python", type=Path, default=REPOSITORY/".venv"/"Scripts"/"python.exe")
    parser.add_argument("--portable-root", type=Path, default=REPOSITORY/".cache"/"portable-pg16")
    parser.add_argument("--port", type=int, default=55432)
    parser.add_argument("--minimum-available-gib", type=float, default=MINIMUM_AVAILABLE_GIB)
    parser.add_argument("--sample-seconds", type=float, default=30.0)
    parser.add_argument("--allow-standby", action="store_true",
                        help="do not ask Windows to keep the machine awake while the tests run")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    cfg = RunConfig(evidence_dir=args.evidence_directory.resolve(), repository_root=args.repository_root.resolve(),
                    python=args.python, port=args.port, tests=tuple(args.tests), candidate=args.candidate,
                    minimum_available_gib=args.minimum_available_gib, sample_seconds=args.sample_seconds,
                    keep_awake=not args.allow_standby)
    return run(cfg, PortableHost(args.portable_root.resolve()))


if __name__ == "__main__":
    sys.exit(main())
