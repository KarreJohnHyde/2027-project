"""Run one GPU training command under a hardware guard (owner decision 2026-11-20: CPU + GPU).

This laptop crashed three times during GPU training: 0x101 CLOCK_WATCHDOG_TIMEOUT, a hard hang, and 0x20001
HYPERVISOR_ERROR at 100 % load with 7.9/8 GB VRAM. Without changing driver or power settings, the guard:
  * writes GPU telemetry every 2 s, flushed and fsynced, so a crash leaves the last readings on disk;
  * pauses (suspends) the job's process tree above --max-temp until it cools below --resume-temp;
  * stops the job when VRAM use passes --max-vram-fraction of the card (the crash-3 condition);
  * optionally duty-cycles the job (--duty-on/--duty-off seconds) so the load is not a sustained 100 %;
  * runs the job below normal priority and records its exit, so an unfinished session marks a fault;
  * ends a job that failed but did not exit (added 2026-11-21 after the malaria run of 2026-11-20 printed a CUDA
    out-of-memory traceback and then sat idle for two hours, blocking the GPU queue). See StallWatch.

Usage: python -m ml_training.gpu_guard --session DIR [options] -- <training command ...>
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import psutil

from ml_training.process_exit import FATAL_EVENT_ENV, FATAL_MARKER as TRAINER_FATAL_EVENT

QUERY = "temperature.gpu,power.draw,utilization.gpu,memory.used,memory.total,clocks.sm"


def parse_reading(line: str) -> dict:
    """One `nvidia-smi --format=csv,noheader,nounits` row for QUERY; unavailable fields become None."""
    fields = [part.strip() for part in line.split(",")]
    if len(fields) != 6:
        raise ValueError("UNEXPECTED_NVIDIA_SMI_ROW")

    def number(value):
        try:
            return float(value)
        except ValueError:
            return None
    temp, power, util, used, total, clock = map(number, fields)
    return {"temp_c": temp, "power_w": power, "util_pct": util, "vram_used_mib": used, "vram_total_mib": total, "sm_mhz": clock}


def decide(reading: dict, *, paused: bool, max_temp: float, resume_temp: float, max_vram_fraction: float) -> str:
    """STOP, PAUSE, RESUME or CONTINUE for one reading."""
    used, total, temp = reading.get("vram_used_mib"), reading.get("vram_total_mib"), reading.get("temp_c")
    if used is not None and total and used / total > max_vram_fraction:
        return "STOP"
    if temp is not None and not paused and temp >= max_temp:
        return "PAUSE"
    if paused and temp is not None and temp <= resume_temp:
        return "RESUME"  # only on a confirmed cool reading; an unknown temperature keeps the pause
    return "CONTINUE"


# Written by ml_training.process_exit.run immediately before it ends a trainer after an unhandled error.
FATAL_MARKER = TRAINER_FATAL_EVENT.encode()
FATAL_EVENT_FILE = "trainer-fatal.json"


class StallWatch:
    """Detects a job that has stopped making progress, counting only seconds in which the job was running.

    Progress is new output in the job log. The watch accumulates consecutive *quiet* seconds: the interval was spent
    running (not suspended), no new output arrived, and the GPU was idle (utilisation at or below ``idle_util_pct``).
    New output, a busy reading or an unknown reading resets the count, so a missing nvidia-smi reading never stops a job.
    The caller charges each interval with the physical state the job was in *during* that interval (Codex round 2,
    R2-G3: paused time used to be charged as running time on the tick a pause ended).

    * STOP_AFTER_FATAL_ERROR: the owned trainer emitted a structured terminal event in the guard's
      fresh session directory but stayed alive through the grace period. Text in its log is diagnostic.
    * ``STOP_STALLED``: quiet for ``stall_s`` with no fatal marker. Off when ``stall_s`` is 0, because long CPU-only
      phases (data preparation, evaluation) can be legitimately quiet on the GPU.
    """

    def __init__(self, log_path: Path, owns_trainer: Callable[[int], bool], *,
                 error_grace_s: float = 120.0, stall_s: float = 0.0, idle_util_pct: float = 5.0):
        self.log_path, self.error_grace_s, self.stall_s, self.idle_util_pct = log_path, error_grace_s, stall_s, idle_util_pct
        self.owns_trainer = owns_trainer
        self.size, self.quiet_s, self.fatal = 0, 0.0, False

    def _new_output(self) -> bool:
        try:
            size = self.log_path.stat().st_size
        except OSError:
            return False
        changed = size != self.size
        self.size = size
        return changed

    def _fatal_event(self) -> bool:
        try:
            record = json.loads(self.log_path.with_name(FATAL_EVENT_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return (
            isinstance(record, dict) and record.get("event") == TRAINER_FATAL_EVENT
            and type(record.get("pid")) is int and record["pid"] > 0 and self.owns_trainer(record["pid"])
            and isinstance(record.get("error"), str) and bool(record["error"])
        )

    def observe(self, *, running: bool, elapsed_s: float, util_pct: float | None) -> str | None:
        marked = not self.fatal and self._fatal_event()
        self.fatal = self.fatal or marked
        if self._new_output() or marked:
            self.quiet_s = 0.0
            return None
        if not running:
            return None
        if util_pct is None or util_pct > self.idle_util_pct:
            self.quiet_s = 0.0
            return None
        self.quiet_s += elapsed_s
        if self.fatal and self.quiet_s >= self.error_grace_s:
            return "STOP_AFTER_FATAL_ERROR"
        if self.stall_s > 0 and self.quiet_s >= self.stall_s:
            return "STOP_STALLED"
        return None


def read_gpu() -> dict | None:
    try:
        output = subprocess.run(["nvidia-smi", f"--query-gpu={QUERY}", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=10, check=True).stdout.strip().splitlines()
        return parse_reading(output[0]) if output else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def tree(process: psutil.Process) -> tuple[list, list[dict]]:
    """The process and its descendants, plus any discovery failure. A refused listing (AccessDenied) still returns the
    root, so the caller can act on what it can see instead of aborting (Codex round 2, R2-G2)."""
    try:
        return [process, *process.children(recursive=True)], []
    except psutil.NoSuchProcess:
        return [], []
    except psutil.AccessDenied as exc:
        return [process], [{"pid": getattr(process, "pid", None), "action": "list_children", "error": type(exc).__name__}]


def signal_members(members, action: str) -> list[dict]:
    """Apply terminate/kill to each member; return the refusals (a member that has already exited is not a failure)."""
    failures = []
    for member in members:
        try:
            getattr(member, action)()
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied as exc:
            failures.append({"pid": member.pid, "action": action, "error": type(exc).__name__})
    return failures


def signal_tree(process: psutil.Process, action: str) -> list[dict]:
    members, failures = tree(process)
    return failures + signal_members(members, action)


class Suspension:
    """One physical suspension per process, whatever the number of pause reasons (heat, duty), from confirmed outcomes.

    Windows counts suspensions: a process suspended twice needs two resumes. The controller therefore records each
    process it has *confirmed* suspended (`held`, keyed by process id and creation time) and never suspends a held
    process again. Physical state is derived from `held`, not assumed from the last request:
      * a refused resume leaves the process held and is retried by `reconcile()` on the next tick (Codex round 2,
        R2-G1: the state used to read "running" while the process stayed suspended);
      * a partially refused suspend retries only the members that refused, so nothing is suspended twice;
      * held descendants are kept as process objects and resumed even after the root has exited, so a descendant can
        no longer vanish from rediscovery while still suspended (R2-G2).
    Heat and duty pauses are reasons; the tree is paused while any reason is active (Codex round 1, D7a)."""

    def __init__(self, process: psutil.Process):
        self.process = process
        self.reasons: set[str] = set()
        self.held: dict[tuple[int, float], psutil.Process] = {}  # keyed by (pid, creation time): PID reuse is not a match

    @property
    def suspended(self) -> bool:
        return bool(self.held)

    def set(self, reason: str, active: bool) -> list[dict]:
        (self.reasons.add if active else self.reasons.discard)(reason)
        return self.reconcile()

    def reconcile(self) -> list[dict]:
        """Move the physical state toward the wanted state; safe to call on every tick."""
        failures: list[dict] = []
        if self.reasons:
            members, failures = tree(self.process)
            for member in members:
                try:
                    key = (member.pid, member.create_time())
                except psutil.NoSuchProcess:
                    continue
                except psutil.AccessDenied as exc:
                    failures.append({"pid": member.pid, "action": "identify_for_suspend", "error": type(exc).__name__})
                    continue
                if key in self.held:
                    continue
                try:
                    member.suspend()
                    self.held[key] = member
                except psutil.NoSuchProcess:
                    pass
                except psutil.AccessDenied as exc:
                    failures.append({"pid": member.pid, "action": "suspend", "error": type(exc).__name__})
        else:
            for key, member in list(self.held.items()):
                try:
                    member.resume()
                    del self.held[key]
                except psutil.NoSuchProcess:
                    del self.held[key]  # it has exited: nothing of it remains suspended
                except psutil.AccessDenied as exc:
                    failures.append({"pid": member.pid, "action": "resume", "error": type(exc).__name__, "still_suspended": True})
        return failures

    def release(self) -> list[dict]:
        self.reasons.clear()
        return self.reconcile()



def owns_trainer(root: psutil.Process, command: list[str], pid: int) -> bool:
    if pid == root.pid:
        return root.is_running()
    if os.name != "nt":
        return False
    # A Windows venv launcher delegates to a direct Python child with the
    # identical argument vector. A worker process has its own command line.
    try:
        return any(member.pid == pid and member.cmdline()[1:] == command[1:]
                   for member in root.children(recursive=False))
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


SESSION_SCHEMA = "medtwin.gpu-guard-session.v1"


def process_identity(pid: int) -> dict:
    """PID and creation time; never raises (an unknown creation time is recorded as None, not guessed)."""
    try:
        return {"pid": pid, "create_time": psutil.Process(pid).create_time()}
    except (psutil.Error, OSError):
        return {"pid": pid, "create_time": None}


def durable_write(path: Path, payload: dict) -> None:
    """Temporary file, fsync, atomic replace (retried while a reader holds the record open on Windows). A power-off or
    crash mid-write leaves the previous complete record, never a truncated one; the stage ledgers parse these records."""
    from ml_training.durable_checkpoint import write_json_durably

    write_json_durably(path, payload)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", type=Path, required=True, help="New directory for telemetry and the session record")
    parser.add_argument("--max-temp", type=float, default=80.0)
    parser.add_argument("--resume-temp", type=float, default=72.0)
    parser.add_argument("--max-vram-fraction", type=float, default=0.75)
    parser.add_argument("--duty-on", type=float, default=0.0, help="Seconds of running between pauses (0: no duty cycle)")
    parser.add_argument("--duty-off", type=float, default=0.0)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--error-grace", type=float, default=120.0,
                        help="Quiet running seconds after the trainer's explicit fatal-error marker before a failed-but-alive job is ended")
    parser.add_argument("--stall-minutes", type=float, default=0.0,
                        help="End a job quiet (no output, idle GPU) for this many running minutes; 0 disables")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a training command is required after --")
    args.session.mkdir(parents=True, exist_ok=False)  # one session directory, one writer
    started, started_monotonic = datetime.now(timezone.utc).isoformat(timespec="seconds"), time.monotonic()
    record = {"schema": SESSION_SCHEMA, "started_at": started, "command": command, "guard": {"pid": os.getpid()},
              "limits": {"max_temp_c": args.max_temp, "resume_temp_c": args.resume_temp,
              "max_vram_fraction": args.max_vram_fraction, "duty_on_s": args.duty_on, "duty_off_s": args.duty_off,
              "error_grace_s": args.error_grace, "stall_minutes": args.stall_minutes},
              "status": "RUNNING_OR_INTERRUPTED", "events": []}
    durable_write(args.session / "session.json", record)
    child, native_job = None, None
    paused_for_heat, peak = False, {"temp_c": 0.0, "vram_used_mib": 0.0, "power_w": 0.0}
    stopped_by, primary, suspension, code = None, None, None, None

    def now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def note(failures: list[dict]) -> None:
        # Signalling outcomes are recorded, not assumed: a refused suspend/resume/terminate is part of the session record.
        if failures:
            record["events"].append({"utc": now(), "event": "SIGNAL_FAILED", "failures": failures})

    try:
        env = {**os.environ, FATAL_EVENT_ENV: str((args.session / FATAL_EVENT_FILE).resolve())}
        with (args.session / "job.log").open("ab") as log:
            if os.name == "nt":
                from backend.app.services.windows_job import WindowsJob

                executable = shutil.which(command[0])
                if executable is None:
                    raise FileNotFoundError(command[0])
                native_job = WindowsJob(memory_limit_bytes=None, max_processes=None)
                child = native_job.spawn([os.path.abspath(executable), *command[1:]], env=env,
                                         stdout=log, stderr=subprocess.STDOUT, below_normal_priority=True)
            else:
                child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        job = psutil.Process(child.pid)
        # PID plus creation time lets recovery tell a live guard or trainer from a reused PID.
        record["trainer"], record["guard"] = process_identity(child.pid), process_identity(os.getpid())
        durable_write(args.session / "session.json", record)
        suspension = Suspension(job)
        duty_paused, phase_elapsed = False, 0.0
        watch = StallWatch(args.session / "job.log", lambda pid: owns_trainer(job, command, pid),
                           error_grace_s=args.error_grace, stall_s=args.stall_minutes * 60)
        last_tick = time.monotonic()
        with (args.session / "telemetry.csv").open("a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["utc", "temp_c", "power_w", "util_pct", "vram_used_mib", "vram_total_mib", "sm_mhz", "state"])
            while child.poll() is None:
                reading = read_gpu() or {}
                # Polling may block. Charge its duration before changing the held processes.
                tick = time.monotonic()
                interval_running, interval_s, last_tick = not suspension.suspended, tick - last_tick, tick
                if duty_paused != interval_running:
                    phase_elapsed += interval_s
                action = decide(reading, paused=paused_for_heat, max_temp=args.max_temp, resume_temp=args.resume_temp,
                                max_vram_fraction=args.max_vram_fraction)
                for key in peak:
                    if reading.get(key) is not None:
                        peak[key] = max(peak[key], reading[key])
                if action == "STOP":
                    record["events"].append({"utc": now(), "event": "STOP_VRAM_LIMIT", "reading": reading})
                    stopped_by = "STOPPED_BY_GUARD"
                    break
                if action == "PAUSE":
                    paused_for_heat = True
                    suspension.reasons.add("heat")
                    record["events"].append({"utc": now(), "event": "PAUSE_TEMPERATURE", "reading": reading})
                    durable_write(args.session / "session.json", record)
                elif action == "RESUME":
                    paused_for_heat = False
                    suspension.reasons.discard("heat")
                    record["events"].append({"utc": now(), "event": "RESUME_TEMPERATURE", "reading": reading})
                    durable_write(args.session / "session.json", record)
                if args.duty_on > 0 and args.duty_off > 0 and not paused_for_heat:
                    phase_limit = args.duty_off if duty_paused else args.duty_on
                    if phase_elapsed >= phase_limit:
                        duty_paused, phase_elapsed = not duty_paused, 0.0
                        (suspension.reasons.add if duty_paused else suspension.reasons.discard)("duty")
                failures = suspension.reconcile()
                note(failures)
                if suspension.suspended != (not interval_running):
                    # Skip the transition latency. The next interval begins with the newly confirmed state.
                    last_tick = time.monotonic()
                state = "PAUSED_HEAT" if paused_for_heat else ("PAUSED_DUTY" if duty_paused else "RUNNING")
                if state == "RUNNING" and suspension.suspended:
                    state = "RESUME_PENDING"
                elif suspension.reasons and (failures or not suspension.suspended):
                    state = "PAUSE_PENDING"
                writer.writerow([now(), *(reading.get(key) for key in
                                 ("temp_c", "power_w", "util_pct", "vram_used_mib", "vram_total_mib", "sm_mhz")), state])
                handle.flush()
                os.fsync(handle.fileno())
                verdict = watch.observe(running=interval_running, elapsed_s=interval_s, util_pct=reading.get("util_pct"))
                if verdict and child.poll() is None:
                    record["events"].append({"utc": now(), "event": verdict, "quiet_running_seconds": round(watch.quiet_s, 1), "reading": reading})
                    stopped_by = "STOPPED_AFTER_FATAL_ERROR" if verdict == "STOP_AFTER_FATAL_ERROR" else "STOPPED_STALLED"
                    break
                time.sleep(args.interval)
    except BaseException as exc:  # noqa: BLE001 - interruption, setup or monitoring/write error: clean up, then re-raise
        primary = exc
        stopped_by = "GUARD_INTERRUPTED"
        record["events"].append({"utc": now(), "event": "GUARD_INTERRUPTED", "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
    finally:
        code, cleanup_failures = cleanup(child, suspension, native_job, note=note)
        record.update(status=stopped_by or ("CLEANUP_FAILED" if cleanup_failures else "EXITED"),
                      exit_code=code, finished_at=now(), peaks=peak,
                      elapsed_monotonic_s=round(time.monotonic() - started_monotonic, 1))
        if cleanup_failures:
            record["cleanup_failures"] = cleanup_failures
        try:
            durable_write(args.session / "session.json", record)
        except Exception as exc:  # noqa: BLE001 - the primary fault, if any, is still raised below
            print(f"SESSION_RECORD_WRITE_FAILED: {type(exc).__name__}", file=sys.stderr)
            record["status"] = "SESSION_RECORD_WRITE_FAILED"
    if primary is not None:
        raise primary  # the original fault, not a cleanup error
    print(json.dumps({"status": record["status"], "exit_code": code, "peaks": peak, "events": len(record["events"])}))
    return 0 if record["status"] == "EXITED" and code == 0 else 1


def cleanup(child, suspension: Suspension | None, native_job, *, note) -> tuple:
    """Containment cleanup covers descendants even after the direct child has exited."""
    failures = []

    def stage(name, action):
        try:
            return action()
        except BaseException as exc:  # keep later cleanup steps and the original guard fault
            failures.append({"stage": name, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            return None

    if suspension is not None:
        stage("release", lambda: note(suspension.release()))
    if native_job is not None:
        closed = stage("close_job", native_job.close)
        if child is not None and closed is False:
            failures.append({"stage": "close_job", "error": "SHUTDOWN_NOT_CONFIRMED"})
        return (stage("reap", child.poll) if child is not None else None), failures
    if child is None:
        return None, failures

    def stop_group():
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    stage("stop_process_group", stop_group)
    return stage("reap", lambda: child.wait(timeout=10)), failures


if __name__ == "__main__":
    sys.exit(main())
