"""Interrupted-run detection on synthetic run folders only (no trainer, GPU, model or medical data)."""
import json

import pytest

from ml_training import run_recovery as recovery


def make(root, name, *, session=None, exit_code=None, epochs=0, resume=False, weights=False, report=False,
         test_started=False, bare=False, unreadable_session=False):
    arm = root / name
    run = arm if bare else arm / "run"
    run.mkdir(parents=True)
    (run / "config.json").write_text("{}")
    lines = [json.dumps({"seconds": i, "epoch": i, "train_loss": 1.0}) for i in range(1, epochs + 1)] + ["not json"]
    (run / "events.jsonl").write_text("\n".join(lines) + "\n")
    if session is not None or unreadable_session:
        guard = arm / "guard-20261127T000000"
        guard.mkdir()
        body = "{truncated" if unreadable_session else json.dumps({"status": session, "exit_code": exit_code})
        (guard / "session.json").write_text(body)
    for flag, file in ((resume, "resume.pt"), (weights, "model.pt"), (report, "report.json"), (test_started, "test-started.json")):
        if flag:
            (run / file).write_bytes(b"x")
    return arm


@pytest.mark.parametrize("kwargs, state", [
    (dict(session="EXITED", exit_code=0, epochs=40, resume=True, weights=True, report=True), "FINISHED"),
    (dict(session="EXITED", exit_code=0, epochs=40, weights=True), "FINISHED_REPORT_MISSING"),
    (dict(session="RUNNING_OR_INTERRUPTED", epochs=12, resume=True), "RESUMABLE"),
    (dict(session="RUNNING_OR_INTERRUPTED"), "INTERRUPTED_NO_CHECKPOINT"),
    (dict(session="EXITED", exit_code=3, epochs=5, resume=True), "FAILED_NEEDS_REVIEW"),
    (dict(session="STOPPED_VRAM", exit_code=1, epochs=5, resume=True), "FAILED_NEEDS_REVIEW"),
    (dict(session="CLEANUP_FAILED", epochs=5, resume=True), "FAILED_NEEDS_REVIEW"),
    (dict(session="EXITED", exit_code=1, weights=True, report=True), "FAILED_NEEDS_REVIEW"),
    (dict(session="RUNNING_OR_INTERRUPTED", epochs=40, resume=True, test_started=True), "TEST_STARTED_NEEDS_OWNER"),
    (dict(unreadable_session=True, resume=True), "FAILED_NEEDS_REVIEW"),
    (dict(session="EXITED", exit_code=0), "UNKNOWN"),
    (dict(bare=True, epochs=3, resume=True), "RESUMABLE"),
])
def test_each_run_state_is_classified_and_never_marked_for_automatic_resume(tmp_path, kwargs, state):
    result = recovery.classify(make(tmp_path, "arm", **kwargs))
    assert result["state"] == state
    assert result["may_resume_automatically"] is False


def test_an_interruption_record_that_forbids_resuming_closes_the_run_whatever_its_name(tmp_path):
    arm = make(tmp_path, "looks-resumable", session="RUNNING_OR_INTERRUPTED", epochs=1, resume=True)
    assert recovery.classify(arm)["state"] == "RESUMABLE"
    (arm / "interruption-record.json").write_text(json.dumps({"resume_permitted": False, "resume_refusal_reason": "superseded"}))
    closed = recovery.classify(arm)
    assert closed["state"] == "CLOSED_ON_RECORD" and closed["recorded_reason"] == "superseded"
    (arm / "interruption-record.json").write_text(json.dumps({"resume_permitted": True}))  # a record cannot grant permission
    assert recovery.classify(arm)["state"] == "RESUMABLE" and recovery.classify(arm)["may_resume_automatically"] is False


def test_epochs_are_counted_and_bad_lines_skipped_and_resume_pt_is_never_loaded(tmp_path):
    arm = make(tmp_path, "arm", session="RUNNING_OR_INTERRUPTED", epochs=7, resume=True)
    (arm / "run/resume.pt").write_bytes(b"not a torch file")  # would fail to unpickle if anything loaded it
    result = recovery.classify(arm)
    assert result["epochs_logged"] == 7 and result["resume_checkpoint"]["bytes"] == len(b"not a torch file")


def test_a_live_process_naming_the_output_folder_means_running_but_a_similar_name_does_not(tmp_path):
    arm = make(tmp_path, "A3-s1", session="RUNNING_OR_INTERRUPTED", epochs=2, resume=True)
    other = make(tmp_path, "A3-s1-interrupted-shutdown", session="RUNNING_OR_INTERRUPTED")
    command = f'python.exe -m ml_training.segment --output {arm / "run"} --epochs 40'
    assert recovery.classify(arm, [command])["state"] == "RUNNING"
    assert recovery.classify(other, [command])["state"] == "INTERRUPTED_NO_CHECKPOINT"
    windows_style = f'python.exe --output "{str(arm / "run").upper()}"'
    assert recovery.classify(arm, [windows_style])["state"] == "RUNNING"


def guarded(tmp_path, name, *, trainer=None, command=None, **kwargs):
    arm = make(tmp_path, name, session="RUNNING_OR_INTERRUPTED", **kwargs)
    record = {"status": "RUNNING_OR_INTERRUPTED", "trainer": trainer, "command": command or []}
    (arm / "guard-20261127T000000" / "session.json").write_text(json.dumps(record))
    return arm


def test_a_recorded_trainer_identity_separates_a_live_trainer_from_a_reused_pid(tmp_path):
    arm = guarded(tmp_path, "arm", trainer={"pid": 4321, "create_time": 1000.0}, epochs=3, resume=True)
    assert recovery.classify(arm, process_lookup=lambda pid: 1000.0)["state"] == "RUNNING"
    reused = recovery.classify(arm, process_lookup=lambda pid: 5000.0)
    assert reused["state"] == "RESUMABLE" and reused["trainer_process"] == "PID_REUSED"
    gone = recovery.classify(arm, process_lookup=lambda pid: None)
    assert gone["state"] == "RESUMABLE" and gone["trainer_process"] == "GONE"


def test_duplicate_trainer_instances_are_reported_before_anything_else(tmp_path):
    arm = make(tmp_path, "arm", session="RUNNING_OR_INTERRUPTED", epochs=3, resume=True)
    out = arm / "run"
    commands = [f"python -m ml_training.segment --output {out}", f"python -m ml_training.segment --output {out} --resume",
                f"python -m ml_training.gpu_guard --session s -- python -m ml_training.segment --output {out}"]
    assert recovery.classify(arm, commands)["state"] == "DUPLICATE_TRAINER_INSTANCES"
    assert recovery.classify(arm, commands[:1] + commands[2:])["state"] == "RUNNING"  # guard plus one trainer is normal


def test_a_resume_checkpoint_that_does_not_match_its_manifest_is_invalid_not_resumable(tmp_path):
    from ml_training import durable_checkpoint as dc
    import torch

    arm = make(tmp_path, "arm", session="RUNNING_OR_INTERRUPTED", epochs=3)
    resume = arm / "run" / "resume.pt"
    for epoch in (2, 3):
        dc.write_checkpoint(resume, {"identity": {}, "epoch": epoch, "model": {"w": torch.zeros(2)}})
    assert recovery.classify(arm)["resume_verification"] == "VALID"
    resume.write_bytes(resume.read_bytes()[:-10] + b"0123456789")
    result = recovery.classify(arm)
    assert result["state"] == "RESUME_CHECKPOINT_INVALID" and result["previous_generation"] == "VALID"


def test_a_changed_trainer_source_or_protocol_blocks_a_resume(tmp_path):
    arm = guarded(tmp_path, "arm", command=["python", "-m", "ml_training.run_recovery"], epochs=3, resume=True)
    protocol = tmp_path / "protocol.json"
    protocol.write_text("{}")
    source = recovery._sha256(recovery.ROOT / "ml_training" / "run_recovery.py")
    (arm / "run" / "config.json").write_text(json.dumps({"config": {"protocol": str(protocol)}}))
    snapshot = {"source_code_sha256": source, "protocol": {"sha256": recovery._sha256(protocol)}}
    (arm / "run" / "source-snapshot.json").write_text(json.dumps(snapshot))
    assert recovery.classify(arm)["state"] == "RESUMABLE"
    protocol.write_text('{"amended": true}')
    blocked = recovery.classify(arm)
    assert blocked["state"] == "RESUME_BLOCKED_IDENTITY_CHANGED" and blocked["protocol"] == "CHANGED"
    (arm / "run" / "source-snapshot.json").write_text(json.dumps({**snapshot, "source_code_sha256": "0" * 64}))
    assert recovery.classify(arm)["trainer_source"] == "CHANGED"


def test_inspection_reports_missing_optimizer_scheduler_or_rng_state(tmp_path):
    import torch

    arm = make(tmp_path, "arm", session="RUNNING_OR_INTERRUPTED", epochs=3)
    resume = arm / "run" / "resume.pt"
    torch.save({"identity": {}, "epoch": 3, "model": {}}, resume)
    incomplete = recovery.classify(arm, inspect_resume=True)
    assert incomplete["state"] == "RESUME_STATE_INCOMPLETE" and incomplete["resume_state"]["missing"] == ["optimizer", "rng"]
    torch.save({"identity": {}, "epoch": 3, "model": {}, "optimizer": {}, "scheduler": None,
                "rng": {"python": None, "numpy": None, "torch": torch.get_rng_state()}}, resume)
    complete = recovery.classify(arm, inspect_resume=True)
    assert complete["state"] == "RESUMABLE" and complete["resume_state"]["scheduler_recorded"] is True
    assert recovery.classify(arm)["state"] == "RESUMABLE" and "resume_state" not in recovery.classify(arm)


def test_recovery_admission_needs_owner_authorization_bound_to_the_checkpoint_and_resources_and_never_launches(tmp_path):
    arm = make(tmp_path, "arm", session="RUNNING_OR_INTERRUPTED", epochs=3, resume=True)
    result = recovery.classify(arm)
    sha = result["resume_sha256"]
    good = {"approved_by": "owner", "approval_source": "chat 2026-11-27", "run_folder": "arm", "resume_checkpoint_sha256": sha}
    ok = dict(on_mains=True, free_gib=8.0, budget_remaining_minutes=100.0, needed_minutes=30.0)
    legacy = recovery.recovery_admission(result, authorization=good, **ok)  # this fixture has no manifest
    assert legacy == {"admitted": True, "refusals": [], "launches": "NONE",
                      "checkpoint_integrity": "LEGACY_NO_MANIFEST_BYTES_BOUND_BY_OWNER_AUTHORIZATION"}
    assert recovery.recovery_admission({**result, "resume_verification": "VALID"}, authorization=good,
                                       **ok)["checkpoint_integrity"] == "MANIFEST_VERIFIED"
    unbound = recovery.recovery_admission(result, authorization={**good, "resume_checkpoint_sha256": "f" * 64}, **ok)
    assert unbound["checkpoint_integrity"] == "NOT_VERIFIED" and unbound["admitted"] is False
    cases = [({**good, "approved_by": "claude"}, ok, "NO_OWNER_AUTHORIZATION"), (None, ok, "NO_OWNER_AUTHORIZATION"),
             ({**good, "run_folder": "other"}, ok, "AUTHORIZATION_FOR_ANOTHER_RUN"),
             ({**good, "resume_checkpoint_sha256": "f" * 64}, ok, "AUTHORIZATION_DOES_NOT_BIND_THIS_CHECKPOINT"),
             (good, {**ok, "on_mains": False}, "NOT_ON_MAINS_POWER"), (good, {**ok, "free_gib": 5.0}, "MEMORY_BELOW_6.0_GIB"),
             (good, {**ok, "needed_minutes": 120.0}, "BUDGET_SHORT_BY_20.0_MINUTES")]
    for authorization, resources, reason in cases:
        decision = recovery.recovery_admission(result, authorization=authorization, **resources)
        assert decision["admitted"] is False and reason in decision["refusals"] and decision["launches"] == "NONE"
    closed = {**result, "state": "INTERRUPTED_NO_CHECKPOINT"}
    assert "STATE_INTERRUPTED_NO_CHECKPOINT" in recovery.recovery_admission(closed, authorization=good, **ok)["refusals"]


def test_scan_counts_states_and_writes_nothing(tmp_path):
    make(tmp_path, "done", session="EXITED", exit_code=0, weights=True, report=True)
    make(tmp_path, "cut", session="RUNNING_OR_INTERRUPTED")
    (tmp_path / "not-a-run").mkdir()
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    result = recovery.scan([tmp_path], processes=[])
    assert result["counts"] == {"FINISHED": 1, "INTERRUPTED_NO_CHECKPOINT": 1}
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before
