"""SYNTAX class-imbalance protocol (arcade-syntax-class-imbalance-v1): the owner-approved stage-2, selection and budget
rules of amendment 4 as code, so that they are applied mechanically rather than by hand.

Reads only run reports, run event logs and gpu_guard session records under the protocol's output folder. It never opens
an image, the confirm half or the test split, and it never trains or predicts.

    python -m ml_training.syntax_stage_selection ledger            # guard minutes and runs used; shows no results
    python -m ml_training.syntax_stage_selection stage1-admit A1   # amendment 5: may this arm start? exit 0 only if admitted
    python -m ml_training.syntax_stage_selection stage1-decide     # amendment 5: single-seed selection after stage 1

Amendment 5 (owner's Option 1, 26 Nov 2026) cancelled stage 2 and set a 300-minute cap for stage 1; ``stage2-plan`` and
``decide`` are kept for the record and refuse to run.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from ml_training.common import ROOT, sha256_file

OUTPUT_ROOT = ROOT / "artifacts/development/syntax-imbalance-v1"
BUDGET_MINUTES = 240.0
MAX_RUNS = 8
SPARE_RUNS = 1  # run 8 stays unused unless the owner authorises it separately
SAFETY = 1.15
EPOCHS = 40
INTERVENTIONS = ("A1", "A2", "A3")
STAGE1_SEED, STAGE2_SEED = 20261122, 20261123
# Amendment 5 (owner's Option 1): stage 1 only, at most 300 guard minutes and 5 runs; stage 2 cancelled.
STAGE1_BUDGET_MINUTES = 300.0
STAGE1_MAX_RUNS = 5
# Amendment 6 (owner, 27 Nov 2026): the owner's power-off at 19:19 UTC on 26 Nov stopped A3 36 s after it started, before
# its first epoch. One replacement run, for A3 only, with the identical command, seed and trainer. The interrupted attempt
# is kept (and still counted) under this name; the 300-minute cap is unchanged.
A3_INTERRUPTED_FOLDER = f"A3-s{STAGE1_SEED}-interrupted-shutdown"
VALIDATION_WORKER_STARTUP_S = 43.4  # per epoch on the original trainer: 44.0 s measured against 0.6 s, 26 Nov 2026
VALIDATION_BUILD_ONCE_S = 44.0      # the corrected trainer builds the validation batches once


def _utc(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return value.astimezone(timezone.utc)


def hundredths(floored_primary: float) -> int:
    """A floored select primary (amendment 2) as a whole number of hundredths; refuses values that are not floored."""
    scaled = float(floored_primary) * 100
    if not math.isfinite(scaled) or abs(scaled - round(scaled)) > 1e-6 or round(scaled) < 0:
        raise ValueError("PRIMARY_NOT_FLOORED_TO_HUNDREDTHS")
    value = round(scaled)
    return int(value)


def run_key(report: dict) -> tuple[float, float]:
    """The run's selection key at its selected checkpoint, as the trainer recorded it."""
    key = report["imbalance"]["selection_key_at_best_epoch"]
    hundredths(key[0])
    return float(key[0]), float(key[1])


def stage2_intervention(stage1_keys: dict[str, tuple[float, float]]) -> str:
    """Highest stage-1 key among A1-A3; an exact tie goes to the lower arm number. A0 plays no part."""
    missing = [arm for arm in INTERVENTIONS if arm not in stage1_keys]
    if missing:
        raise ValueError(f"STAGE1_INTERVENTION_RUNS_MISSING: {missing}")
    return max(INTERVENTIONS, key=lambda arm: (tuple(stage1_keys[arm]), -INTERVENTIONS.index(arm)))


def arm_decision(intervention_keys: list[tuple[float, float]], a0_keys: list[tuple[float, float]]) -> dict:
    """Mean floored primary over the two seeds, compared exactly as integer sums of hundredths; strictly greater wins."""
    if len(intervention_keys) != 2 or len(a0_keys) != 2:
        raise ValueError("TWO_SEEDS_PER_ARM_REQUIRED")
    intervention = sum(hundredths(key[0]) for key in intervention_keys)
    baseline = sum(hundredths(key[0]) for key in a0_keys)
    return {"intervention_sum_hundredths": intervention, "a0_sum_hundredths": baseline,
            "intervention_mean_floored_primary": intervention / 200, "a0_mean_floored_primary": baseline / 200,
            "decision": "INTERVENTION_SELECTED" if intervention > baseline else "NO_INTERVENTION_SELECTED"}


def frozen_candidate(keys_by_seed: dict[int, tuple[float, float]]) -> int:
    """Within the selected arm, the run with the higher key; an exact tie goes to the lower seed."""
    if not keys_by_seed:
        raise ValueError("NO_RUNS_IN_SELECTED_ARM")
    return max(sorted(keys_by_seed), key=lambda seed: (tuple(keys_by_seed[seed]), -seed))


def _telemetry_end(session_dir: Path) -> datetime | None:
    path = session_dir / "telemetry.csv"
    if not path.is_file():
        return None
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    return _utc(rows[-1]["utc"]) if rows else None


def session_window(session_file: Path) -> tuple[datetime, datetime, bool]:
    """Start and end of one guard session. A session without finished_at (killed) ends at its last telemetry sample."""
    session = json.loads(session_file.read_text(encoding="utf-8"))
    start = _utc(session["started_at"])
    if session.get("finished_at"):
        return start, _utc(session["finished_at"]), True
    end = _telemetry_end(session_file.parent)
    if end is None:
        raise ValueError(f"GUARD_SESSION_END_UNKNOWN: {session_file}")
    return start, end, False


def session_minutes(session_file: Path) -> float:
    """Guard wall minutes of one session, rounded up to 0.1 minute (heat and duty pauses included)."""
    start, end, _finished = session_window(session_file)
    return math.ceil((end - start).total_seconds() / 6 - 1e-9) / 10


def a3_replacement_allowed(root: Path = OUTPUT_ROOT) -> bool:
    """Amendment 6 applies only while the interrupted A3 attempt is on record: its folder, its interruption record, and no
    checkpoint (an attempt that finished was not interrupted)."""
    interrupted = root / A3_INTERRUPTED_FOLDER
    return ((interrupted / "interruption-record.json").is_file() and any(interrupted.glob("guard-*/session.json"))
            and not (interrupted / "run/model.pt").is_file())


def stage1_max_runs(arm: str | None = None, root: Path = OUTPUT_ROOT) -> int:
    """Amendment 5's 5 runs; amendment 6 adds exactly one, usable only by A3."""
    return STAGE1_MAX_RUNS + (1 if arm in (None, "A3") and a3_replacement_allowed(root) else 0)


def ledger(root: Path = OUTPUT_ROOT) -> dict:
    """Every run folder with a guard session counts as a run, aborted ones included; every session's minutes count."""
    runs = {}
    for run_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        sessions = sorted(run_dir.glob("guard-*/session.json"))
        if sessions:
            runs[run_dir.name] = {"sessions": len(sessions), "guard_minutes": round(sum(session_minutes(s) for s in sessions), 1),
                                  "finished": (run_dir / "run/model.pt").is_file()}
    used = round(sum(run["guard_minutes"] for run in runs.values()), 1)
    return {"runs": runs, "runs_used": len(runs), "guard_minutes_used": used,
            "guard_minutes_remaining": round(STAGE1_BUDGET_MINUTES - used, 1), "budget_minutes": STAGE1_BUDGET_MINUTES,
            "max_runs": stage1_max_runs(None, root),
            "budget_basis": "amendment 5 (stage 1 only; stage 2 cancelled)"
                            + ("; amendment 6 (one replacement run for the interrupted A3)" if a3_replacement_allowed(root) else "")}


def _run_started(run_dir: Path) -> datetime:
    run_id = json.loads((run_dir / "run/config.json").read_text(encoding="utf-8"))["run_id"]
    return datetime.strptime(run_id.rsplit("-", 1)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def run_timing(run_dir: Path) -> dict:
    """Start-up, slowest epoch and finish of one uninterrupted guard session, from the guard record and the trainer's
    epoch events (seconds since the trainer's run clock started, which the run ID dates to the second)."""
    sessions = sorted(run_dir.glob("guard-*/session.json"))
    if len(sessions) != 1:
        raise ValueError(f"PROJECTION_NEEDS_ONE_UNINTERRUPTED_SESSION: {run_dir.name} has {len(sessions)}")
    start, end, finished = session_window(sessions[0])
    if not finished:
        raise ValueError(f"PROJECTION_NEEDS_A_FINISHED_SESSION: {run_dir.name}")
    events = [json.loads(line) for line in (run_dir / "run/events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    if any(event.get("event") == "resumed" for event in events):
        raise ValueError(f"PROJECTION_NEEDS_ONE_UNINTERRUPTED_SESSION: {run_dir.name} was resumed")
    seconds = [float(event["seconds"]) for event in events if "epoch" in event and "train_loss" in event]
    if len(seconds) < 2:
        raise ValueError(f"PROJECTION_NEEDS_TWO_EPOCHS: {run_dir.name}")
    clock = _run_started(run_dir)
    first = (clock - start).total_seconds() + seconds[0]
    finish = (end - clock).total_seconds() - seconds[-1]
    return {"run": run_dir.name, "epochs": len(seconds), "startup_s": round(first, 1),
            "slowest_epoch_s": round(max(b - a for a, b in zip(seconds, seconds[1:])), 1), "finish_s": round(finish, 1),
            "guard_s": round((end - start).total_seconds(), 1)}


def stage2_projection(timings: list[dict]) -> float:
    """Minutes for ONE stage-2 run: largest start-up + 40 x largest slowest epoch + largest finish, maxima taken separately."""
    if len(timings) != len(INTERVENTIONS):
        raise ValueError("PROJECTION_NEEDS_A1_A2_A3")
    seconds = (max(t["startup_s"] for t in timings) + EPOCHS * max(t["slowest_epoch_s"] for t in timings)
               + max(t["finish_s"] for t in timings))
    return seconds / 60


def stage2_admission(used_minutes: float, runs_used: int, projection_minutes: float) -> dict:
    needed = SAFETY * 2 * projection_minutes
    remaining = BUDGET_MINUTES - used_minutes
    runs_after = runs_used + 2
    reasons = []
    if remaining < needed:
        reasons.append(f"GUARD_MINUTES_SHORT_BY_{needed - remaining:.1f}")
    if runs_after > MAX_RUNS - SPARE_RUNS:
        reasons.append(f"RUN_LIMIT: stage 2 would make {runs_after} runs; run {MAX_RUNS} is spare")
    return {"projection_minutes_per_run": round(projection_minutes, 1), "needed_minutes": round(needed, 1),
            "remaining_minutes": round(remaining, 1), "runs_used": runs_used, "runs_after_stage2": runs_after,
            "admitted": not reasons, "refusals": reasons}


def _report(run_dir: Path) -> dict:
    path = run_dir / "run/report.json"
    if not path.is_file():
        raise ValueError(f"RUN_NOT_FINISHED: {run_dir.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _finished(run_dir: Path) -> bool:
    return (run_dir / "run/model.pt").is_file()


def _protocol_has_amendment_5(protocol: Path) -> bool:
    amendments = json.loads(protocol.read_text(encoding="utf-8")).get("amendments", [])
    return any("300 guard minutes" in json.dumps(item) and "stage 2" in json.dumps(item).lower() for item in amendments)


def a0_projection_minutes(a0_dir: Path) -> float:
    """Amendment 5: one corrected-trainer arm projected from A0's last (resumed) guard session on the original trainer."""
    sessions = sorted(a0_dir.glob("guard-*/session.json"))
    if not sessions:
        raise ValueError("A0_HAS_NO_GUARD_SESSION")
    start, end, finished = session_window(sessions[-1])
    if not finished or not _finished(a0_dir):
        raise ValueError("A0_NOT_FINISHED")
    events = [json.loads(line) for line in (a0_dir / "run/events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    resumed = [i for i, event in enumerate(events) if event.get("event") == "resumed"]
    session_events = events[resumed[-1] + 1:] if resumed else events
    epochs = sum(1 for event in session_events if "epoch" in event and "train_loss" in event)
    if epochs < 2:
        raise ValueError("A0_LAST_SESSION_TOO_SHORT")
    seconds = (end - start).total_seconds() / epochs * EPOCHS - EPOCHS * VALIDATION_WORKER_STARTUP_S + VALIDATION_BUILD_ONCE_S
    return seconds / 60


def stage1_projection(root: Path = OUTPUT_ROOT) -> tuple[float, str]:
    """Largest measured finished intervention arm (one uninterrupted session) if any; otherwise the A0-based estimate."""
    measured = []
    for arm in INTERVENTIONS:
        run_dir = root / f"{arm}-s{STAGE1_SEED}"
        sessions = sorted(run_dir.glob("guard-*/session.json"))
        if _finished(run_dir) and len(sessions) == 1 and session_window(sessions[0])[2]:
            measured.append(session_minutes(sessions[0]))
    if measured:
        return max(measured), "MEASURED_FINISHED_INTERVENTION_ARM"
    return a0_projection_minutes(root / f"A0-s{STAGE1_SEED}"), "A0_LAST_SESSION_MINUS_VALIDATION_WORKER_STARTUP"


def stage1_admission(arm: str, root: Path = OUTPUT_ROOT,
                     protocol: Path = ROOT / "docs/validation/protocols/arcade-syntax-class-imbalance-v1.json") -> dict:
    """Amendment 5: start this arm only if 300 minus every guard minute used >= 1.15 x (arms not yet finished) x projection."""
    if arm not in INTERVENTIONS:
        raise ValueError(f"NOT_AN_INTERVENTION_ARM: {arm}")
    refusals = []
    if not _protocol_has_amendment_5(protocol):
        refusals.append("AMENDMENT_5_NOT_MERGED_INTO_PROTOCOL")
    if _finished(root / f"{arm}-s{STAGE1_SEED}"):
        return {"arm": arm, "admitted": False, "refusals": ["ALREADY_FINISHED"]}
    try:
        projection, basis = stage1_projection(root)
    except ValueError as error:
        return {"arm": arm, "admitted": False, "refusals": refusals + [str(error)]}
    book = ledger(root)
    pending = [a for a in INTERVENTIONS if not _finished(root / f"{a}-s{STAGE1_SEED}")]
    new_runs = sum(1 for a in pending if not (root / f"{a}-s{STAGE1_SEED}").is_dir()
                   or not any((root / f"{a}-s{STAGE1_SEED}").glob("guard-*/session.json")))
    needed = SAFETY * len(pending) * projection
    remaining = STAGE1_BUDGET_MINUTES - book["guard_minutes_used"]
    if remaining < needed:
        refusals.append(f"GUARD_MINUTES_SHORT_BY_{needed - remaining:.1f}")
    limit = stage1_max_runs(arm, root)
    if book["runs_used"] + new_runs > limit:
        refusals.append(f"RUN_LIMIT: {book['runs_used']} used + {new_runs} new > {limit}")
    return {"arm": arm, "arms_not_finished": pending, "projection_minutes_per_arm": round(projection, 1),
            "projection_basis": basis, "needed_minutes": round(needed, 1), "remaining_minutes": round(remaining, 1),
            "runs_used": book["runs_used"], "admitted": not refusals, "refusals": refusals}


def stage1_decide(root: Path = OUTPUT_ROOT) -> dict:
    """Amendment 5: single-seed selection among finished A1-A3; strictly greater floored primary than A0, else none."""
    a0 = run_key(_report(root / f"A0-s{STAGE1_SEED}"))
    keys, excluded = {}, {}
    for arm in INTERVENTIONS:
        run_dir = root / f"{arm}-s{STAGE1_SEED}"
        if not (run_dir / "run/report.json").is_file():
            excluded[arm] = "NOT_RUN_OR_NOT_FINISHED"
            continue
        keys[arm] = run_key(_report(run_dir))
    result = {"a0_key": a0, "intervention_keys": keys, "excluded": excluded, "seed": STAGE1_SEED,
              "label": "SINGLE_SEED_EXPLORATORY"}
    if not keys:
        return {**result, "decision": "NO_INTERVENTION_SELECTED", "reason": "NO_FINISHED_INTERVENTION_ARM",
                "confirm_half": "NOT_OPENED"}
    best = max(keys, key=lambda arm: (tuple(keys[arm]), -INTERVENTIONS.index(arm)))
    result["best_intervention"] = best
    if hundredths(keys[best][0]) > hundredths(a0[0]):
        checkpoint = root / f"{best}-s{STAGE1_SEED}/run/model.pt"
        return {**result, "decision": "INTERVENTION_SELECTED",
                "frozen_candidate": {"arm": best, "seed": STAGE1_SEED, "checkpoint": str(checkpoint),
                                     "sha256": sha256_file(checkpoint)},
                "confirm_half": "NOT_OPENED_AWAITING_OWNER_DECISION"}
    return {**result, "decision": "NO_INTERVENTION_SELECTED", "confirm_half": "NOT_OPENED"}


def stage2_plan(root: Path = OUTPUT_ROOT) -> dict:
    runs = {arm: root / f"{arm}-s{STAGE1_SEED}" for arm in INTERVENTIONS}
    keys = {arm: run_key(_report(path)) for arm, path in runs.items()}
    timings = [run_timing(path) for path in runs.values()]
    book = ledger(root)
    return {"stage1_intervention_keys": keys, "stage2_intervention": stage2_intervention(keys), "timings": timings,
            "admission": stage2_admission(book["guard_minutes_used"], book["runs_used"], stage2_projection(timings)), "ledger": book}


def decide(root: Path = OUTPUT_ROOT) -> dict:
    stage1 = {arm: run_key(_report(root / f"{arm}-s{STAGE1_SEED}")) for arm in INTERVENTIONS}
    arm = stage2_intervention(stage1)
    intervention = {seed: run_key(_report(root / f"{arm}-s{seed}")) for seed in (STAGE1_SEED, STAGE2_SEED)}
    baseline = {seed: run_key(_report(root / f"A0-s{seed}")) for seed in (STAGE1_SEED, STAGE2_SEED)}
    result = {"stage2_intervention": arm, **arm_decision(list(intervention.values()), list(baseline.values()))}
    if result["decision"] == "INTERVENTION_SELECTED":
        seed = frozen_candidate(intervention)
        checkpoint = root / f"{arm}-s{seed}/run/model.pt"
        result["frozen_candidate"] = {"arm": arm, "seed": seed, "checkpoint": str(checkpoint), "sha256": sha256_file(checkpoint)}
    else:
        result["confirm_half"] = "NOT_OPENED"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("ledger", "stage1-admit", "stage1-decide", "stage2-plan", "decide"))
    parser.add_argument("arm", nargs="?")
    parser.add_argument("--root", type=Path, default=OUTPUT_ROOT)
    args = parser.parse_args(argv)
    if args.command in ("stage2-plan", "decide"):
        print("STAGE_2_CANCELLED_BY_AMENDMENT_5: use stage1-decide")
        return 2
    if args.command == "stage1-admit":
        result = stage1_admission(args.arm, args.root)
        print(json.dumps(result, indent=2, default=str))
        return 0 if result["admitted"] else 1
    action = {"ledger": ledger, "stage1-decide": stage1_decide}[args.command]
    print(json.dumps(action(args.root), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
