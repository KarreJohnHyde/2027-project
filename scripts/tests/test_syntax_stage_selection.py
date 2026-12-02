"""ml_training/syntax_stage_selection.py: the owner-approved SYNTAX stage-2, selection and budget rules (amendment 4).

Synthetic run folders only (reports, event logs and guard records); no image, model or GPU. One test reads the two real
recorded guard sessions to check the ledger's minutes against the hand-reconciled 5.6 and 18.6.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from ml_training import syntax_stage_selection as stages

T0 = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)


def make_run(root, name, *, startup_offset=10, seconds=(100.0, 150.0, 210.0), finish=30.0, key=None, killed=False,
             resumed=False, sessions=1, guard_start=T0):
    run_dir = root / name
    (run_dir / "run").mkdir(parents=True)
    clock = guard_start + timedelta(seconds=startup_offset)
    (run_dir / "run/config.json").write_text(json.dumps({"run_id": f"model-abc-{clock.strftime('%Y%m%dT%H%M%SZ')}"}))
    events = [{"seconds": s, "epoch": i + 1, "train_loss": 1.0} for i, s in enumerate(seconds)]
    if resumed:
        events.insert(1, {"seconds": 0.0, "event": "resumed"})
    (run_dir / "run/events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    end = clock + timedelta(seconds=seconds[-1] + finish)
    for number in range(sessions):
        guard = run_dir / f"guard-2026112{number}T000000"
        guard.mkdir()
        session = {"started_at": guard_start.isoformat()}
        if not killed:
            session["finished_at"] = end.isoformat()
        (guard / "session.json").write_text(json.dumps(session))
        (guard / "telemetry.csv").write_text(f"utc,state\n{guard_start.isoformat()},RUNNING\n{end.isoformat()},RUNNING\n")
    if key is not None:
        (run_dir / "run/report.json").write_text(json.dumps({"imbalance": {"selection_key_at_best_epoch": list(key)}}))
        (run_dir / "run/model.pt").write_bytes(name.encode())
    return run_dir


@pytest.mark.parametrize("value, expected", [(0.0, 0), (0.23, 23), (0.99, 99), (0.07, 7)])
def test_floored_primaries_become_whole_hundredths(value, expected):
    assert stages.hundredths(value) == expected


@pytest.mark.parametrize("value", [0.235, float("nan"), -0.01, 0.000083])
def test_unfloored_or_invalid_primaries_are_refused(value):
    with pytest.raises(ValueError, match="PRIMARY_NOT_FLOORED"):
        stages.hundredths(value)


def test_the_stage2_intervention_is_the_best_of_a1_to_a3_whatever_a0_scored():
    keys = {"A0": (0.5, 0.9), "A1": (0.0, 0.30), "A2": (0.01, 0.10), "A3": (0.0, 0.50)}
    assert stages.stage2_intervention(keys) == "A2"  # a higher floored primary beats a higher foreground Dice; A0 ignored
    assert stages.stage2_intervention({"A1": (0.0, 0.4), "A2": (0.0, 0.3), "A3": (0.0, 0.4)}) == "A1"  # exact tie: lower arm
    assert stages.stage2_intervention({"A1": (0.0, 0.3), "A2": (0.0, 0.4), "A3": (0.0, 0.4)}) == "A2"
    with pytest.raises(ValueError, match="STAGE1_INTERVENTION_RUNS_MISSING"):
        stages.stage2_intervention({"A1": (0.0, 0.3), "A2": (0.0, 0.4)})


def test_the_intervention_must_be_strictly_better_and_sums_are_exact():
    tie = stages.arm_decision([(0.07, 0.5), (0.01, 0.5)], [(0.08, 0.1), (0.0, 0.1)])  # 0.07 + 0.01 vs 0.08: a float trap
    assert tie["decision"] == "NO_INTERVENTION_SELECTED" and tie["intervention_sum_hundredths"] == tie["a0_sum_hundredths"] == 8
    assert stages.arm_decision([(0.0, 0.9), (0.0, 0.9)], [(0.0, 0.1), (0.0, 0.1)])["decision"] == "NO_INTERVENTION_SELECTED"
    win = stages.arm_decision([(0.05, 0.2), (0.04, 0.2)], [(0.08, 0.3), (0.0, 0.3)])
    assert win["decision"] == "INTERVENTION_SELECTED" and win["intervention_mean_floored_primary"] == 0.045
    with pytest.raises(ValueError, match="TWO_SEEDS_PER_ARM_REQUIRED"):
        stages.arm_decision([(0.05, 0.2)], [(0.0, 0.3), (0.0, 0.3)])


def test_the_frozen_candidate_is_the_higher_key_and_a_tie_goes_to_the_lower_seed():
    assert stages.frozen_candidate({20261123: (0.05, 0.2), 20261122: (0.05, 0.2)}) == 20261122
    assert stages.frozen_candidate({20261122: (0.05, 0.2), 20261123: (0.05, 0.3)}) == 20261123


def test_the_ledger_counts_aborted_sessions_and_rounds_minutes_up(tmp_path):
    make_run(tmp_path, "A0-aborted", seconds=(100.0, 200.0), finish=23.0, killed=True)  # 10 + 200 + 23 = 233 s -> 3.9 min
    make_run(tmp_path, "A1-s20261122", seconds=(100.0, 150.0, 210.0), finish=30.0)  # 250 s -> 4.2 min
    (tmp_path / "A0-original-trainer").mkdir()  # no guard session: not a run
    book = stages.ledger(tmp_path)
    assert book["runs_used"] == 2 and book["runs"]["A0-aborted"]["guard_minutes"] == 3.9
    # Amendment 5 (owner's Option 1) raised the stage-1 cap from 240 to 300 guard minutes: 300 - 8.1 = 291.9.
    assert book["guard_minutes_used"] == 8.1 and book["guard_minutes_remaining"] == 291.9 and book["budget_minutes"] == 300.0


def test_projection_takes_each_maximum_separately_and_admission_is_conservative(tmp_path):
    timings = [stages.run_timing(make_run(tmp_path, "A1", startup_offset=10, seconds=(100.0, 160.0, 210.0), finish=30.0)),
               stages.run_timing(make_run(tmp_path, "A2", startup_offset=20, seconds=(100.0, 150.0, 200.0), finish=40.0)),
               stages.run_timing(make_run(tmp_path, "A3", startup_offset=5, seconds=(85.0, 155.0, 200.0), finish=20.0))]
    assert [(t["startup_s"], t["slowest_epoch_s"], t["finish_s"]) for t in timings] == [(110.0, 60.0, 30.0), (120.0, 50.0, 40.0), (90.0, 70.0, 20.0)]
    projection = stages.stage2_projection(timings)
    assert projection == pytest.approx((120 + 40 * 70 + 40) / 60)  # 49.33 minutes per stage-2 run
    assert stages.stage2_admission(used_minutes=126.0, runs_used=5, projection_minutes=projection)["admitted"] is True
    refused = stages.stage2_admission(used_minutes=127.0, runs_used=5, projection_minutes=projection)
    assert refused["admitted"] is False and refused["refusals"] == ["GUARD_MINUTES_SHORT_BY_0.5"]
    over = stages.stage2_admission(used_minutes=24.2, runs_used=6, projection_minutes=projection)
    assert over["admitted"] is False and over["refusals"][0].startswith("RUN_LIMIT")  # run 8 is spare


@pytest.mark.parametrize("change, error", [({"resumed": True}, "UNINTERRUPTED"), ({"sessions": 2}, "UNINTERRUPTED"),
                                           ({"killed": True}, "FINISHED_SESSION"), ({"seconds": (100.0,)}, "TWO_EPOCHS")])
def test_the_projection_refuses_runs_it_cannot_time_honestly(tmp_path, change, error):
    with pytest.raises(ValueError, match=error):
        stages.run_timing(make_run(tmp_path, "A1", **change))


def test_plan_and_decision_read_only_reports_and_freeze_the_selected_checkpoint(tmp_path):
    for arm, key in {"A0": (0.0, 0.40), "A1": (0.0, 0.41), "A2": (0.02, 0.30), "A3": (0.01, 0.45)}.items():
        make_run(tmp_path, f"{arm}-s20261122", key=key)
    plan = stages.stage2_plan(tmp_path)
    assert plan["stage2_intervention"] == "A2" and plan["admission"]["admitted"] is True and plan["ledger"]["runs_used"] == 4
    make_run(tmp_path, "A2-s20261123", key=(0.03, 0.28))
    make_run(tmp_path, "A0-s20261123", key=(0.0, 0.42))
    result = stages.decide(tmp_path)
    assert result["decision"] == "INTERVENTION_SELECTED" and result["frozen_candidate"]["seed"] == 20261123
    assert result["frozen_candidate"]["sha256"] == stages.sha256_file(tmp_path / "A2-s20261123/run/model.pt")


def test_the_two_recorded_syntax_sessions_give_the_reconciled_minutes():
    sessions = {"A0-s20261122-aborted-amendment2/guard-20261126T140230": 5.6, "A0-s20261122/guard-20261126T141046": 18.6}
    for relative, minutes in sessions.items():
        path = stages.OUTPUT_ROOT / relative / "session.json"
        if not path.is_file():
            pytest.skip("recorded SYNTAX runs not on this host")
        assert stages.session_minutes(path) == minutes


# Amendment 5 (owner's Option 1): stage 1 only under 300 guard minutes, per-arm admission, single-seed selection.

def protocol_file(tmp_path, merged=True):
    amendment = {"clarifications": ["Budget: at most 300 guard minutes in total ... Stage 2 (runs 6-7) is cancelled"]}
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps({"amendments": [{"date": "x"}] + ([amendment] if merged else [])}))
    return path


def finished_a0(root):
    # Two guard sessions (paused, then resumed after epoch 1); the last one is used for the projection.
    return make_run(root, "A0-s20261122", seconds=(100.0, 150.0, 210.0), finish=30.0, resumed=True, sessions=2,
                    key=(0.0, 0.35))


def test_the_a0_based_projection_removes_the_validation_worker_start_up(tmp_path):
    a0 = finished_a0(tmp_path)
    # last session: 10 + 210 + 30 = 250 s for the 2 epochs after the resume -> 125 s/epoch on the original trainer
    expected = (250 / 2 * 40 - 40 * 43.4 + 44.0) / 60
    assert stages.a0_projection_minutes(a0) == pytest.approx(expected)
    assert stages.stage1_projection(tmp_path) == (pytest.approx(expected), "A0_LAST_SESSION_MINUS_VALIDATION_WORKER_STARTUP")


def test_a1_is_admitted_only_when_all_three_arms_fit_with_the_safety_factor(tmp_path):
    finished_a0(tmp_path)
    admitted = stages.stage1_admission("A1", tmp_path, protocol_file(tmp_path))
    assert admitted["admitted"] is True and admitted["arms_not_finished"] == ["A1", "A2", "A3"]
    assert admitted["needed_minutes"] == pytest.approx(round(1.15 * 3 * admitted["projection_minutes_per_arm"], 1), abs=0.11)
    make_run(tmp_path, "A0-s20261122-aborted", seconds=(100.0, 6300.0), finish=0.0, killed=True)  # about 105 more minutes
    refused = stages.stage1_admission("A1", tmp_path, protocol_file(tmp_path))
    assert refused["admitted"] is False and refused["refusals"][0].startswith("GUARD_MINUTES_SHORT_BY_")


def test_admission_needs_the_merged_amendment_and_respects_the_five_run_limit(tmp_path):
    finished_a0(tmp_path)
    assert stages.stage1_admission("A1", tmp_path, protocol_file(tmp_path, merged=False))["refusals"] == [
        "AMENDMENT_5_NOT_MERGED_INTO_PROTOCOL"]
    for name in ("aborted", "extra-1", "extra-2"):
        make_run(tmp_path, f"X-{name}", seconds=(1.0, 2.0), finish=0.0)
    refused = stages.stage1_admission("A1", tmp_path, protocol_file(tmp_path))
    assert any(reason.startswith("RUN_LIMIT") for reason in refused["refusals"])


def test_amendment_6_adds_one_replacement_run_for_a3_only_while_the_interrupted_attempt_is_on_record(tmp_path):
    finished_a0(tmp_path)
    make_run(tmp_path, "A0-s20261122-aborted", seconds=(1.0, 2.0), finish=0.0, killed=True)
    for arm in ("A1", "A2"):
        make_run(tmp_path, f"{arm}-s20261122", seconds=(100.0, 150.0, 210.0), finish=30.0, key=(0.01, 0.3))
    interrupted = make_run(tmp_path, stages.A3_INTERRUPTED_FOLDER, seconds=(1.0, 2.0), finish=0.0, killed=True)
    # Without the interruption record the folder is just a fifth run: a fresh A3 would be the sixth and is refused.
    assert stages.stage1_max_runs("A3", tmp_path) == 5
    assert any(r.startswith("RUN_LIMIT: 5 used + 1 new > 5") for r in stages.stage1_admission("A3", tmp_path, protocol_file(tmp_path))["refusals"])
    (interrupted / "interruption-record.json").write_text("{}")
    assert stages.stage1_max_runs("A3", tmp_path) == 6 and stages.stage1_max_runs("A1", tmp_path) == 5
    admitted = stages.stage1_admission("A3", tmp_path, protocol_file(tmp_path))
    assert admitted["admitted"] is True and admitted["runs_used"] == 5 and admitted["arms_not_finished"] == ["A3"]
    book = stages.ledger(tmp_path)
    assert book["max_runs"] == 6 and "amendment 6" in book["budget_basis"]
    # Once the replacement A3 exists the cap is spent: a further A3 attempt would be a seventh run.
    make_run(tmp_path, "A3-s20261122", seconds=(1.0, 2.0), finish=0.0, killed=True)
    make_run(tmp_path, "A3-s20261122-another", seconds=(1.0, 2.0), finish=0.0, killed=True)
    assert stages.ledger(tmp_path)["runs_used"] == 7
    assert any(r.startswith("RUN_LIMIT: 7 used + 0 new > 6") for r in stages.stage1_admission("A3", tmp_path, protocol_file(tmp_path))["refusals"])
    # An interrupted folder that holds a finished checkpoint was not interrupted: no replacement run.
    (interrupted / "run/model.pt").write_bytes(b"x")
    assert stages.stage1_max_runs("A3", tmp_path) == 5


def test_after_an_arm_finishes_the_measured_arm_replaces_the_estimate(tmp_path):
    finished_a0(tmp_path)
    make_run(tmp_path, "A1-s20261122", seconds=(100.0, 150.0, 210.0), finish=30.0, key=(0.0, 0.3))  # 250 s -> 4.2 min
    projection, basis = stages.stage1_projection(tmp_path)
    assert (projection, basis) == (4.2, "MEASURED_FINISHED_INTERVENTION_ARM")
    result = stages.stage1_admission("A2", tmp_path, protocol_file(tmp_path))
    assert result["arms_not_finished"] == ["A2", "A3"] and result["admitted"] is True
    assert stages.stage1_admission("A1", tmp_path, protocol_file(tmp_path))["refusals"] == ["ALREADY_FINISHED"]


def test_single_seed_selection_needs_strict_superiority_and_never_opens_the_confirm_half(tmp_path):
    make_run(tmp_path, "A0-s20261122", key=(0.01, 0.40))
    make_run(tmp_path, "A1-s20261122", key=(0.01, 0.55))  # same floored primary as A0: a tie, not a win
    tie = stages.stage1_decide(tmp_path)
    assert tie["decision"] == "NO_INTERVENTION_SELECTED" and tie["confirm_half"] == "NOT_OPENED"
    assert tie["excluded"] == {"A2": "NOT_RUN_OR_NOT_FINISHED", "A3": "NOT_RUN_OR_NOT_FINISHED"}
    make_run(tmp_path, "A3-s20261122", key=(0.02, 0.10))
    win = stages.stage1_decide(tmp_path)
    assert win["decision"] == "INTERVENTION_SELECTED" and win["best_intervention"] == "A3"
    assert win["label"] == "SINGLE_SEED_EXPLORATORY" and win["confirm_half"] == "NOT_OPENED_AWAITING_OWNER_DECISION"
    assert win["frozen_candidate"]["sha256"] == stages.sha256_file(tmp_path / "A3-s20261122/run/model.pt")


def test_the_cancelled_stage2_commands_refuse(capsys):
    assert stages.main(["stage2-plan"]) == 2 and stages.main(["decide"]) == 2
    assert "STAGE_2_CANCELLED_BY_AMENDMENT_5" in capsys.readouterr().out
