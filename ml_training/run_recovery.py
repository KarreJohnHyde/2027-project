"""Read-only interrupted-run detection after a power-off, sign-out or crash.

On 26 Nov 2026 the owner's power-off stopped SYNTAX A3 36 s after it started; on 6, 20, 21 and 22 Nov other power-offs
and a Windows Update restart stopped every detached job. Each time the state of every run had to be reconstructed by
hand. This module does that reconstruction mechanically and never acts on it:

    python -m ml_training.run_recovery scan artifacts/development/syntax-imbalance-v1 [more roots...]

It reads run folders (gpu_guard session records, the trainer's events, ``resume.pt`` presence, ``model.pt`` and
``report.json``, the test-started marker, interruption records) and the live process table, and classifies each run:

- ``RUNNING``: a live process names this run's output folder.
- ``FINISHED``: ``model.pt`` and ``report.json`` exist (and the last guard session, if any, exited cleanly).
- ``FINISHED_REPORT_MISSING``: weights without a report (an evaluation or report write did not complete). Review.
- ``TEST_STARTED_NEEDS_OWNER``: the protected-test marker exists and the run did not finish. Never resumed
  automatically: a second pass would be a second look at the test data.
- ``FAILED_NEEDS_REVIEW``: the guard recorded a stop, a cleanup failure or a non-zero exit. A failure is not an
  interruption and is never resumed without review.
- ``RESUMABLE``: interrupted (guard record left RUNNING_OR_INTERRUPTED, or no guard) with an epoch checkpoint
  (``resume.pt``) and no test marker. Whether it MAY be resumed is a separate question: the protocol and the owner's
  authorization decide, so ``may_resume_automatically`` is always False here.
- ``INTERRUPTED_NO_CHECKPOINT``: interrupted before any epoch checkpoint. A rerun from scratch is a new run and needs
  the authorization its protocol requires.
- ``RESUME_CHECKPOINT_INVALID``: ``resume.pt`` does not match the SHA-256 its durable manifest recorded.
- ``RESUME_BLOCKED_IDENTITY_CHANGED``: the trainer source or the protocol changed since the run recorded them.
- ``RESUME_STATE_INCOMPLETE`` (with ``--inspect``): the state lacks model, optimizer, RNG or epoch, or does not load.
- ``DUPLICATE_TRAINER_INSTANCES``: more than one live trainer names the output folder.
- The guard's recorded trainer PID and creation time separate a live trainer from a reused PID (``trainer_process``).
- ``recovery_admission`` decides whether an authorised resume would be admissible (owner authorization bound to the
  exact checkpoint, verified checkpoint, mains power, memory, budget); it never launches anything.
- ``CLOSED_ON_RECORD``: an ``interruption-record.json`` says ``"resume_permitted": false`` (for example a run superseded
  by a protocol amendment, or one replaced by an authorized rerun). Never resumed; kept as evidence.
- ``NOT_STARTED`` and ``UNKNOWN``.

Folder names are never interpreted: only records and files decide.

Nothing is written, moved, locked, resumed or restarted. For a run that is not running, ``resume.pt`` is hashed against
its durable manifest; it is unpickled (weights only) only with ``--inspect``. A running run's files are not read.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

ROOT = Path(__file__).resolve().parents[1]
GUARD_FAILURE_STATUSES = ("CLEANUP_FAILED", "SESSION_RECORD_WRITE_FAILED")
INTERRUPTED_STATUS = "RUNNING_OR_INTERRUPTED"


def _read_json(path: Path) -> Optional[dict]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _epochs(events_file: Path) -> tuple[int, list[str]]:
    """Completed training epochs and the named events in the trainer's log; unreadable lines are skipped, not fatal."""
    if not events_file.is_file():
        return 0, []
    epochs, named = 0, []
    for line in events_file.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            if "epoch" in event and "train_loss" in event:
                epochs += 1
            if "event" in event:
                named.append(str(event["event"]))
    return epochs, named


def _sessions(arm: Path) -> list[dict]:
    records = []
    for path in sorted(arm.glob("guard-*/session.json")):
        record = _read_json(path)
        records.append({"session": path.parent.name, "readable": record is not None,
                        "status": (record or {}).get("status"), "exit_code": (record or {}).get("exit_code"),
                        "started_at": (record or {}).get("started_at"), "finished_at": (record or {}).get("finished_at"),
                        "trainer": (record or {}).get("trainer"), "command": (record or {}).get("command")})
    return records


def _trainer_process(session: Optional[dict], lookup: Optional[Callable[[int], Optional[float]]]) -> str:
    """ALIVE only when the recorded PID still exists with the recorded creation time; a different creation time is a
    reused PID, not the trainer."""
    identity = (session or {}).get("trainer") or {}
    pid, created = identity.get("pid"), identity.get("create_time")
    if pid is None or lookup is None:
        return "UNRECORDED"
    actual = lookup(pid)
    if actual is None:
        return "GONE"
    if created is None:
        return "ALIVE_IDENTITY_UNVERIFIED"
    return "ALIVE" if abs(actual - created) < 1.0 else "PID_REUSED"


def _sha256(path: Path) -> Optional[str]:
    from ml_training.durable_checkpoint import sha256_file

    return sha256_file(path) if path.is_file() else None


def _identity_checks(run: Path, session: Optional[dict]) -> dict:
    """Has the trainer source or the protocol changed since the run recorded them? (A resume would then be refused.)"""
    snapshot = _read_json(run / "source-snapshot.json") or {}
    config = (_read_json(run / "config.json") or {}).get("config") or {}
    command = (session or {}).get("command") or []
    module = next((command[i + 1] for i, part in enumerate(command[:-1]) if part == "-m" and "gpu_guard" not in command[i + 1]), None)
    trainer = "UNRECORDED"
    if module and snapshot.get("source_code_sha256"):
        current = _sha256(ROOT / (module.replace(".", "/") + ".py"))
        trainer = "UNCHANGED" if current == snapshot["source_code_sha256"] else "CHANGED"
    recorded = (snapshot.get("imbalance") or {}).get("protocol_sha256") or (snapshot.get("protocol") or {}).get("sha256")
    protocol_file = config.get("imbalance_protocol") or config.get("protocol")
    protocol = "UNRECORDED"
    if recorded and protocol_file:
        protocol = "UNCHANGED" if _sha256(ROOT / protocol_file.replace("\\", "/")) == recorded else "CHANGED"
    return {"trainer_source": trainer, "protocol": protocol}


def _inspect_resume(resume: Path) -> dict:
    """Opt-in: load the resume state (weights_only) and report missing training-state parts. Never for a running run."""
    from ml_training.durable_checkpoint import torch_load_trusted

    try:
        state = torch_load_trusted(resume)
    except Exception as error:  # noqa: BLE001 - an unloadable state is a finding, not a crash
        return {"loadable": False, "error": f"{type(error).__name__}: {str(error)[:200]}"}
    keys = set(state) if isinstance(state, dict) else set()
    return {"loadable": True, "missing": sorted({"identity", "epoch", "model", "optimizer", "rng"} - keys),
            "scheduler_recorded": "scheduler" in keys, "rng_parts": sorted((state.get("rng") or {}).keys()) if isinstance(state, dict) else []}


def _normalise(text: str) -> str:
    return text.replace("\\", "/").lower()


def _running(run: Path, processes: Iterable[str]) -> bool:
    """True when a live command line names this run's output folder (absolute, or relative to the project root)."""
    names = {_normalise(str(run.resolve()))}
    try:
        names.add(_normalise(str(run.resolve().relative_to(ROOT))))
    except ValueError:
        pass
    for command in processes:
        line = _normalise(command)
        if any(name in line and (line.split(name, 1)[1][:1] in ("", " ", '"', "/")) for name in names):
            return True
    return False


def classify(arm: Path, processes: Iterable[str] = (), *, process_lookup: Optional[Callable[[int], Optional[float]]] = None,
             inspect_resume: bool = False) -> dict:
    """One run folder: either an arm folder holding guard sessions and ``run/``, or a bare trainer output folder."""
    run = arm / "run" if (arm / "run").is_dir() else arm
    sessions = _sessions(arm)
    last = sessions[-1] if sessions else None
    epochs, named = _epochs(run / "events.jsonl")
    resume = run / "resume.pt"
    processes = list(processes)
    trainers = [c for c in processes if _running(run, [c]) and "gpu_guard" not in c]
    trainer_process = _trainer_process(last, process_lookup) if last and last["status"] == INTERRUPTED_STATUS else "NOT_APPLICABLE"
    facts: dict[str, Any] = {
        "folder": str(arm), "run_folder": str(run), "guard_sessions": sessions, "epochs_logged": epochs,
        "named_events": named, "resume_checkpoint": ({"bytes": resume.stat().st_size, "modified_utc": datetime.fromtimestamp(
            resume.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")} if resume.is_file() else None),
        "weights": (run / "model.pt").is_file(), "report": (run / "report.json").is_file(),
        "test_started": any(run.glob("*test-started.json")),
        "interruption_record": (arm / "interruption-record.json").is_file() or (run / "interruption-record.json").is_file(),
        "trainer_process": trainer_process, "live_trainer_commands": len(trainers),
        "may_resume_automatically": False,
    }
    if len(trainers) > 1:
        return {**facts, "state": "DUPLICATE_TRAINER_INSTANCES",
                "action": f"{len(trainers)} live trainer processes name this output folder; review before anything else."}
    if _running(run, processes) or trainer_process in ("ALIVE", "ALIVE_IDENTITY_UNVERIFIED"):
        return {**facts, "state": "RUNNING", "action": "Leave it alone."}
    if resume.is_file():
        from ml_training.durable_checkpoint import verify

        checked = verify(resume)
        facts.update(resume_verification=checked["state"], resume_sha256=checked.get("sha256"),
                     previous_generation=checked.get("previous"))
        if inspect_resume:
            facts["resume_state"] = _inspect_resume(resume)
    facts.update(_identity_checks(run, last))
    record = _read_json(arm / "interruption-record.json") or _read_json(run / "interruption-record.json") or {}
    if record.get("resume_permitted") is False:
        return {**facts, "state": "CLOSED_ON_RECORD", "recorded_reason": record.get("resume_refusal_reason") or record.get("cause"),
                "action": "Closed by its interruption record; never resume. Kept as evidence."}
    if any(not s["readable"] for s in sessions):
        return {**facts, "state": "FAILED_NEEDS_REVIEW", "action": "A guard session record is unreadable; review before any step."}
    if facts["weights"] and facts["report"]:
        if last and (last["status"] != "EXITED" or last["exit_code"] not in (0, None)):
            return {**facts, "state": "FAILED_NEEDS_REVIEW",
                    "action": "Weights and report exist but the last guard session did not exit cleanly; review."}
        return {**facts, "state": "FINISHED", "action": "None."}
    if facts["weights"]:
        return {**facts, "state": "FINISHED_REPORT_MISSING",
                "action": "Weights without a report: the evaluation or report write did not complete. Review; do not retrain."}
    if facts["test_started"]:
        return {**facts, "state": "TEST_STARTED_NEEDS_OWNER",
                "action": "The protected test pass had started; never resume automatically. Owner decision."}
    if last and (last["status"] in GUARD_FAILURE_STATUSES or str(last["status"] or "").startswith("STOPPED")
                 or (last["status"] == "EXITED" and last["exit_code"] not in (0, None))):
        return {**facts, "state": "FAILED_NEEDS_REVIEW",
                "action": f"Guard recorded {last['status']} (exit {last['exit_code']}): a failure, not an interruption. Review."}
    interrupted = last is None or last["status"] == INTERRUPTED_STATUS
    if not interrupted:
        return {**facts, "state": "UNKNOWN", "action": "Unrecognised guard state; review."}
    if not sessions and not (run / "config.json").is_file():
        return {**facts, "state": "NOT_STARTED", "action": "None."}
    if facts["resume_checkpoint"]:
        if facts.get("resume_verification") in ("HASH_MISMATCH", "MANIFEST_CORRUPT"):
            return {**facts, "state": "RESUME_CHECKPOINT_INVALID",
                    "action": "resume.pt does not match its manifest. Review; an explicit, recorded recovery of the previous "
                              f"generation is possible only if it verifies (previous: {facts.get('previous_generation')})."}
        if "CHANGED" in (facts["trainer_source"], facts["protocol"]):
            return {**facts, "state": "RESUME_BLOCKED_IDENTITY_CHANGED",
                    "action": f"Trainer source {facts['trainer_source']}, protocol {facts['protocol']} since the run started; "
                              "the trainer would refuse a resume. Review."}
        missing = (facts.get("resume_state") or {}).get("missing")
        if missing or (facts.get("resume_state") or {}).get("loadable") is False:
            return {**facts, "state": "RESUME_STATE_INCOMPLETE",
                    "action": f"The resume state lacks {missing or 'a loadable payload'}; an exact continuation is impossible. Review."}
        return {**facts, "state": "RESUMABLE",
                "action": "An epoch checkpoint exists. Resume only if the run's protocol and the owner's authorization "
                          "permit it, with the identical command (the trainer refuses any changed identity)."}
    return {**facts, "state": "INTERRUPTED_NO_CHECKPOINT",
            "action": "Interrupted before any epoch checkpoint. A rerun from scratch is a new run: it needs the "
                      "authorization its protocol requires."}


def recovery_admission(result: dict, *, authorization: Optional[dict], on_mains: bool, free_gib: float,
                       budget_remaining_minutes: float, needed_minutes: float, min_free_gib: float = 6.0) -> dict:
    """Would an authorised resume of this run be admissible now? A decision only: nothing is ever launched here.

    Requires: the RESUMABLE state (which already excludes a changed trainer source or protocol, an invalid checkpoint
    and an incomplete state); an owner authorization naming this folder and binding the exact resume.pt SHA-256; a
    checkpoint that verifies against its manifest, or a legacy file with no manifest whose bytes the authorization
    binds; mains power; free memory; and remaining budget."""
    refusals = []
    if result.get("state") != "RESUMABLE":
        refusals.append(f"STATE_{result.get('state')}")
    auth = authorization or {}
    if auth.get("approved_by") != "owner" or not str(auth.get("approval_source", "")).strip():
        refusals.append("NO_OWNER_AUTHORIZATION")
    elif Path(result.get("folder", "")).name != auth.get("run_folder"):
        refusals.append("AUTHORIZATION_FOR_ANOTHER_RUN")
    elif auth.get("resume_checkpoint_sha256") != result.get("resume_sha256"):
        refusals.append("AUTHORIZATION_DOES_NOT_BIND_THIS_CHECKPOINT")
    verification = result.get("resume_verification")
    if verification not in ("VALID", "NO_MANIFEST"):
        refusals.append(f"CHECKPOINT_{verification}")
    # A legacy checkpoint has no manifest, so it is never reported as manifest-verified; only the owner's
    # authorization, which names its exact SHA-256, vouches for its bytes.
    integrity = ("MANIFEST_VERIFIED" if verification == "VALID" else
                 "LEGACY_NO_MANIFEST_BYTES_BOUND_BY_OWNER_AUTHORIZATION" if verification == "NO_MANIFEST"
                 and "AUTHORIZATION_DOES_NOT_BIND_THIS_CHECKPOINT" not in refusals and "NO_OWNER_AUTHORIZATION" not in refusals
                 else "NOT_VERIFIED")
    if not on_mains:
        refusals.append("NOT_ON_MAINS_POWER")
    if free_gib < min_free_gib:
        refusals.append(f"MEMORY_BELOW_{min_free_gib}_GIB")
    if budget_remaining_minutes < needed_minutes:
        refusals.append(f"BUDGET_SHORT_BY_{needed_minutes - budget_remaining_minutes:.1f}_MINUTES")
    return {"admitted": not refusals, "refusals": refusals, "checkpoint_integrity": integrity, "launches": "NONE"}


def _run_folders(root: Path) -> list[Path]:
    """Arm folders (with guard sessions) and bare trainer folders (with config.json) directly under ``root``."""
    found = []
    for child in sorted(p for p in root.iterdir() if p.is_dir()):
        if any(child.glob("guard-*/session.json")) or (child / "run").is_dir() or (child / "config.json").is_file():
            found.append(child)
    return found


def live_commands() -> list[str]:
    import psutil

    commands = []
    for process in psutil.process_iter(["cmdline"]):
        try:
            if process.info["cmdline"]:
                commands.append(" ".join(process.info["cmdline"]))
        except (psutil.Error, TypeError):
            continue
    return commands


def live_creation_time(pid: int) -> Optional[float]:
    import psutil

    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, ValueError):
        return None


def scan(roots: Iterable[Path], processes: Optional[list[str]] = None, *,
         process_lookup: Optional[Callable[[int], Optional[float]]] = None, inspect_resume: bool = False) -> dict:
    commands = live_commands() if processes is None else processes
    lookup = process_lookup or (live_creation_time if processes is None else None)
    runs = [classify(folder, commands, process_lookup=lookup, inspect_resume=inspect_resume)
            for root in roots for folder in _run_folders(root)]
    counts: dict[str, int] = {}
    for run in runs:
        counts[run["state"]] = counts.get(run["state"], 0) + 1
    return {"scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "counts": counts, "runs": runs,
            "note": "Read-only classification; nothing was resumed, restarted, moved or written."}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("scan",))
    parser.add_argument("roots", nargs="+", type=Path)
    parser.add_argument("--summary", action="store_true", help="one line per run instead of the full record")
    parser.add_argument("--inspect", action="store_true",
                        help="also load each non-running resume.pt (weights only) to check optimizer, scheduler and RNG state")
    args = parser.parse_args(argv)
    result = scan(args.roots, inspect_resume=args.inspect)
    if args.summary:
        for run in result["runs"]:
            print(f"{run['state']:<28} epochs={run['epochs_logged']:<3} {Path(run['folder']).name}")
        print(json.dumps(result["counts"]))
    else:
        print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
