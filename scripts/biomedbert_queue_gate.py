"""BiomedBERT Phase 1 queue gate: may the next development task start now? And a recorded runner for one task.

    python scripts/biomedbert_queue_gate.py gate <task>   # exit 0 admitted, 10 wait (transient), 20 hold for review
    python scripts/biomedbert_queue_gate.py run <task>    # gate, then develop with a durable start/exit record

Exit codes 10 and 20 are distinct from 1, which Python uses for an uncaught exception (a failed task).

WAIT (transient; the queue retries): SYNTAX A3 has not ended yet; on battery; less than 6 GiB free memory; a conflicting
trainer is running; less than 5 GiB free disk.

HOLD (needs review; the queue stops and starts nothing):
- SYNTAX A3 ended without a clean exit ("A3 replacement stopped" logged);
- the A3 checkpoint is missing, or its SHA-256 differs from the one its report recorded;
- the registered protocol's SHA-256 differs from the one fixed at registration (commit bd1daab8c6);
- another BiomedBERT queue instance is running;
- a previous task run was interrupted: its start record has no exit and its process is gone, or its PID now belongs to
  a different process (PID reuse is detected by process creation time). It is never restarted silently;
- the task froze a candidate but wrote no development report (interrupted after freezing);
- the task's last attempt FAILED, unless ``<task>.review.json`` records the owner's RETRY_APPROVED for that exact
  attempt (matched by its start time); an approved retry archives the failed attempt's record first. A refusal by
  develop's own resource check (``SystemExit: NOT_ADMITTED``, before any work) is a wait, not a failure: it is recorded
  as NOT_ADMITTED and retried after the queue's wait interval;
- the 4-hour Phase 1 budget is spent.

Encoder and data hashes are verified by the develop step itself, before training. Held-out files are never read here.
A mains-power loss during a task does not stop it (there is no mid-task checkpoint in the registered protocol); the
next task waits for mains power, and if the battery runs out the interrupted task is held for review by its record.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROTOCOL = ROOT / "docs/validation/protocols/biomedbert-phase1-v1.json"
PROTOCOL_SHA256 = "773522f18fe5eddb7b67ee45412bdffc8a2d126631d37a556a6d5b882d25ae35"
OUT = ROOT / "_derived/experiments/biomedbert-phase1-v1"
STATE_DIR = OUT / "queue-state"
SYNTAX_LOG = ROOT / "artifacts/training/resumable/gpu_syntax_imbalance_2026-11-26.log"
A3_RUN = ROOT / "artifacts/development/syntax-imbalance-v1/A3-s20261122/run"
QUEUE_MARKER = "cpu_biomedbert_phase1_develop"
BUDGET_SECONDS = 4 * 3600
WAIT, HOLD = "WAIT", "HOLD"
EXIT = {"ADMIT": 0, "ALREADY_DEVELOPED": 0, WAIT: 10, HOLD: 20}


@dataclass
class Probe:
    """Everything the gate observes, injectable for tests."""
    syntax_log: str = ""
    a3_checkpoint_sha256: Optional[str] = None
    a3_report_sha256: Optional[str] = None
    protocol_sha256: str = ""
    on_battery: bool = False
    free_gib: float = 0.0
    disk_gib: float = 0.0
    trainers_running: list[str] = field(default_factory=list)
    other_queues: list[int] = field(default_factory=list)
    task_record: Optional[dict] = None
    review_record: Optional[dict] = None
    process_alive: Callable[[int, float], bool] = lambda pid, created: False
    frozen_without_report: bool = False
    report_exists: bool = False
    budget_used_s: float = 0.0


def decide(task: str, probe: Probe) -> dict:
    holds, waits = [], []
    log = probe.syntax_log
    if "A3 replacement stopped" in log:
        holds.append("SYNTAX_A3_DID_NOT_END_CLEANLY")
    elif "A3 replacement end" not in log:
        waits.append("SYNTAX_A3_NOT_ENDED")
    else:
        if probe.a3_checkpoint_sha256 is None:
            holds.append("A3_CHECKPOINT_MISSING")
        elif probe.a3_checkpoint_sha256 != probe.a3_report_sha256:
            holds.append("A3_CHECKPOINT_HASH_DIFFERS_FROM_ITS_REPORT")
    if probe.protocol_sha256 != PROTOCOL_SHA256:
        holds.append("PROTOCOL_HASH_MISMATCH")
    if probe.other_queues:
        holds.append(f"DUPLICATE_QUEUE: {len(probe.other_queues)} other instance(s)")
    record = probe.task_record
    if record and record.get("status") == "STARTED":
        if probe.process_alive(record.get("pid", -1), record.get("create_time", -1.0)):
            holds.append("TASK_ALREADY_RUNNING")
        else:
            holds.append("INTERRUPTED_PREVIOUS_TRAINING: start record without exit; process gone or PID reused")
    refused_before_work = str((record or {}).get("error", "")).startswith("SystemExit: NOT_ADMITTED")
    if record and record.get("status") == "FAILED" and not refused_before_work:
        review = probe.review_record or {}
        if not (review.get("reviewed_by") == "owner" and review.get("decision") == "RETRY_APPROVED"
                and review.get("failed_attempt_started_utc") == record.get("started_utc")):
            holds.append("PREVIOUS_ATTEMPT_FAILED_NEEDS_OWNER_REVIEW")
    if probe.frozen_without_report:
        holds.append("FROZEN_CANDIDATE_WITHOUT_DEVELOPMENT_REPORT")
    if probe.budget_used_s >= BUDGET_SECONDS:
        holds.append("PHASE1_BUDGET_SPENT")
    if probe.on_battery:
        waits.append("ON_BATTERY")
    if probe.free_gib < 6.0:
        waits.append(f"MEMORY_BELOW_6_GIB: {probe.free_gib:.2f}")
    if probe.disk_gib < 5.0:
        waits.append(f"DISK_BELOW_5_GIB: {probe.disk_gib:.1f}")
    if probe.trainers_running:
        waits.append(f"TRAINER_RUNNING: {len(probe.trainers_running)}")
    verdict = "HOLD" if holds else "WAIT" if waits else "ADMIT"
    already = probe.report_exists and not holds
    return {"task": task, "verdict": "ALREADY_DEVELOPED" if already else verdict, "holds": holds, "waits": waits}


def _sha(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _alive(pid: int, created: float) -> bool:
    import psutil

    try:
        return abs(psutil.Process(pid).create_time() - created) < 1.0
    except (psutil.Error, ValueError):
        return False


def live_probe(task: str) -> Probe:
    import shutil

    import psutil

    from scripts.run_biomedbert_phase1 import TRAINER_MARKERS

    me = psutil.Process(os.getpid())
    own = {me.pid, *(parent.pid for parent in me.parents())}
    trainers, queues = [], []
    for process in psutil.process_iter(["pid", "cmdline"]):
        if process.info["pid"] in own or not process.info["cmdline"]:
            continue
        line = " ".join(process.info["cmdline"])
        if QUEUE_MARKER in line and process.info["cmdline"][0].lower().endswith("cmd.exe"):
            queues.append(process.info["pid"])
        elif any(marker in line for marker in TRAINER_MARKERS):
            trainers.append(line)
    report = A3_RUN / "report.json"
    battery = psutil.sensors_battery()
    ledger = OUT / "ledger.json"
    used = sum(e["seconds"] for e in json.loads(ledger.read_text(encoding="utf-8"))) if ledger.is_file() else 0.0
    record_path = STATE_DIR / f"{task}.json"
    review_path = STATE_DIR / f"{task}.review.json"
    return Probe(
        syntax_log=SYNTAX_LOG.read_text(encoding="utf-8", errors="replace") if SYNTAX_LOG.is_file() else "",
        a3_checkpoint_sha256=_sha(A3_RUN / "model.pt"),
        a3_report_sha256=json.loads(report.read_text(encoding="utf-8")).get("checkpoint_sha256") if report.is_file() else None,
        protocol_sha256=_sha(PROTOCOL) or "", on_battery=bool(battery is not None and not battery.power_plugged),
        free_gib=psutil.virtual_memory().available / 2**30, disk_gib=shutil.disk_usage(ROOT).free / 2**30,
        trainers_running=trainers, other_queues=queues,
        task_record=json.loads(record_path.read_text(encoding="utf-8")) if record_path.is_file() else None,
        review_record=json.loads(review_path.read_text(encoding="utf-8")) if review_path.is_file() else None,
        process_alive=_alive, frozen_without_report=((OUT / task / "frozen-candidate.json").is_file()
                                                     and not (OUT / task / "development-report.json").is_file()),
        report_exists=(OUT / task / "development-report.json").is_file(), budget_used_s=used)


def _record(task: str, value: dict) -> None:
    from ml_training.durable_checkpoint import write_json_durably

    write_json_durably(STATE_DIR / f"{task}.json", value)


def run(task: str) -> int:
    import psutil

    result = decide(task, live_probe(task))
    print(json.dumps(result))
    if result["verdict"] != "ADMIT":
        return EXIT[result["verdict"]]
    me = psutil.Process(os.getpid())
    previous = STATE_DIR / f"{task}.json"
    if previous.is_file():  # an approved retry: keep the failed attempt's record as evidence, never overwrite it
        old = json.loads(previous.read_text(encoding="utf-8"))
        archived = STATE_DIR / f"{task}.attempt-{str(old.get('started_utc', 'unknown')).replace(':', '')}.json"
        with archived.open("x", encoding="utf-8") as handle:
            json.dump(old, handle, indent=2)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _record(task, {"task": task, "status": "STARTED", "pid": me.pid, "create_time": me.create_time(), "started_utc": started})
    from scripts.run_biomedbert_phase1 import develop

    try:
        report = develop(task)
    except SystemExit as refusal:
        if not str(refusal).startswith("NOT_ADMITTED"):
            raise
        # develop's own resource check refused before any work (for example memory still being released by the
        # previous task): a wait, not a failure. Recorded as such; the queue retries after its wait interval.
        _record(task, {"task": task, "status": "NOT_ADMITTED", "pid": me.pid, "started_utc": started,
                       "ended_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "refusal": str(refusal)[:300]})
        return EXIT[WAIT]
    except BaseException as error:  # recorded, then re-raised: a failed task is held for review, never retried silently
        _record(task, {"task": task, "status": "FAILED", "pid": me.pid, "started_utc": started,
                       "ended_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                       "error": f"{type(error).__name__}: {str(error)[:300]}"})
        raise
    _record(task, {"task": task, "status": "EXITED", "pid": me.pid, "started_utc": started, "chosen_index": report["chosen_index"],
                   "ended_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("gate", "run"))
    parser.add_argument("task")
    args = parser.parse_args(argv)
    if args.command == "run":
        return run(args.task)
    result = decide(args.task, live_probe(args.task))
    print(json.dumps(result))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
