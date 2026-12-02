"""BiomedBERT queue gate decisions on injected observations (no process, power, model or corpus is touched)."""
import os
import subprocess

import pytest

from scripts import biomedbert_queue_gate as gate

END = "[..] stage 1 A3 replacement end\n"
SHA = "c" * 64


def ready(**change):
    values = dict(syntax_log=END, a3_checkpoint_sha256=SHA, a3_report_sha256=SHA, protocol_sha256=gate.PROTOCOL_SHA256,
                  on_battery=False, free_gib=7.5, disk_gib=40.0)
    values.update(change)
    return gate.Probe(**values)


def test_all_conditions_met_admits():
    assert gate.decide("ncbi-disease-ner", ready()) == {"task": "ncbi-disease-ner", "verdict": "ADMIT", "holds": [], "waits": []}


@pytest.mark.parametrize("change, reason", [
    (dict(syntax_log="[..] A3 seed start\n"), "SYNTAX_A3_NOT_ENDED"),
    (dict(on_battery=True), "ON_BATTERY"),  # mains power lost before launch
    (dict(free_gib=5.9), "MEMORY_BELOW_6_GIB"),
    (dict(disk_gib=4.0), "DISK_BELOW_5_GIB"),
    (dict(trainers_running=["python -m ml_training.segment --output x"]), "TRAINER_RUNNING"),
])
def test_transient_conditions_wait(change, reason):
    result = gate.decide("bc5cdr-ner", ready(**change))
    assert result["verdict"] == "WAIT" and any(w.startswith(reason) for w in result["waits"]) and not result["holds"]


@pytest.mark.parametrize("change, reason", [
    (dict(syntax_log="[..] A3 replacement stopped (admission refusal or ...)\n"), "SYNTAX_A3_DID_NOT_END_CLEANLY"),
    (dict(a3_checkpoint_sha256=None), "A3_CHECKPOINT_MISSING"),
    (dict(a3_checkpoint_sha256="d" * 64), "A3_CHECKPOINT_HASH_DIFFERS_FROM_ITS_REPORT"),
    (dict(protocol_sha256="e" * 64), "PROTOCOL_HASH_MISMATCH"),
    (dict(other_queues=[4242]), "DUPLICATE_QUEUE"),
    (dict(frozen_without_report=True), "FROZEN_CANDIDATE_WITHOUT_DEVELOPMENT_REPORT"),
    (dict(budget_used_s=4 * 3600), "PHASE1_BUDGET_SPENT"),
])
def test_conditions_needing_review_hold_even_when_resources_are_fine(change, reason):
    result = gate.decide("bioscope-cues", ready(**change))
    assert result["verdict"] == "HOLD" and any(h.startswith(reason) for h in result["holds"])


def test_an_interrupted_previous_run_is_held_whether_its_pid_is_gone_or_reused():
    record = {"status": "STARTED", "pid": 1234, "create_time": 1000.0}
    gone = gate.decide("bioscope-scope", ready(task_record=record, process_alive=lambda pid, created: False))
    assert gone["verdict"] == "HOLD" and gone["holds"][0].startswith("INTERRUPTED_PREVIOUS_TRAINING")
    # A live process with the same PID but another creation time is a reused PID, not the task: still interrupted.
    reused = gate.decide("bioscope-scope", ready(task_record=record,
                                                 process_alive=lambda pid, created: created == 2000.0))
    assert reused["holds"][0].startswith("INTERRUPTED_PREVIOUS_TRAINING")
    running = gate.decide("bioscope-scope", ready(task_record=record, process_alive=lambda pid, created: created == 1000.0))
    assert running["holds"] == ["TASK_ALREADY_RUNNING"]
    # A finished or failed record is not an interruption; a failed one is reported by the queue log, not retried here.
    assert gate.decide("bioscope-scope", ready(task_record={**record, "status": "EXITED"}))["verdict"] == "ADMIT"


def test_a_failed_attempt_is_held_until_the_owner_approves_a_retry_of_that_exact_attempt():
    failed = {"status": "FAILED", "started_utc": "2026-11-27T07:54:47+00:00", "error": "ValueError"}
    assert "PREVIOUS_ATTEMPT_FAILED_NEEDS_OWNER_REVIEW" in gate.decide("bioscope-cues", ready(task_record=failed))["holds"]
    approval = {"reviewed_by": "owner", "decision": "RETRY_APPROVED", "failed_attempt_started_utc": failed["started_utc"]}
    assert gate.decide("bioscope-cues", ready(task_record=failed, review_record=approval))["verdict"] == "ADMIT"
    for wrong in ({**approval, "reviewed_by": "claude"}, {**approval, "decision": "HOLD"},
                  {**approval, "failed_attempt_started_utc": "2026-11-27T09:00:00+00:00"}):
        assert gate.decide("bioscope-cues", ready(task_record=failed, review_record=wrong))["verdict"] == "HOLD"


def test_a_refusal_by_develops_own_admission_is_a_wait_not_a_failure(tmp_path, monkeypatch):
    import json

    import scripts.run_biomedbert_phase1 as runner

    monkeypatch.setattr(gate, "STATE_DIR", tmp_path)
    monkeypatch.setattr(gate, "live_probe", lambda task: ready())

    def refuse(task):
        raise SystemExit("NOT_ADMITTED: ['MEMORY_BELOW_6.0_GIB: 5.51']")

    monkeypatch.setattr(runner, "develop", refuse)
    assert gate.run("bioscope-scope") == gate.EXIT["WAIT"]
    record = json.loads((tmp_path / "bioscope-scope.json").read_text(encoding="utf-8"))
    assert record["status"] == "NOT_ADMITTED" and "MEMORY_BELOW" in record["refusal"]
    assert gate.decide("bioscope-scope", ready(task_record=record))["verdict"] == "ADMIT"
    # A record written before this fix, with the same refusal misfiled as FAILED, is still a refusal, not a failure.
    misfiled = {"status": "FAILED", "started_utc": "x", "error": "SystemExit: NOT_ADMITTED: ['MEMORY_BELOW_6.0_GIB: 5.51']"}
    assert gate.decide("bioscope-scope", ready(task_record=misfiled))["verdict"] == "ADMIT"
    other_exit = {"status": "FAILED", "started_utc": "x", "error": "SystemExit: PROTOCOL_CHANGED_SINCE_FREEZE"}
    assert gate.decide("bioscope-scope", ready(task_record=other_exit))["verdict"] == "HOLD"


def test_an_approved_retry_archives_the_failed_attempt_record(tmp_path, monkeypatch):
    import json

    import scripts.run_biomedbert_phase1 as runner

    monkeypatch.setattr(gate, "STATE_DIR", tmp_path)
    failed = {"task": "bioscope-cues", "status": "FAILED", "started_utc": "2026-11-27T07:54:47+00:00"}
    (tmp_path / "bioscope-cues.json").write_text(json.dumps(failed), encoding="utf-8")
    monkeypatch.setattr(gate, "live_probe", lambda task: ready())
    monkeypatch.setattr(runner, "develop", lambda task: {"chosen_index": 1})
    assert gate.run("bioscope-cues") == 0
    archived = json.loads((tmp_path / "bioscope-cues.attempt-2026-11-27T075447+0000.json").read_text(encoding="utf-8"))
    assert archived == failed
    assert json.loads((tmp_path / "bioscope-cues.json").read_text(encoding="utf-8"))["status"] == "EXITED"


def test_power_lost_during_training_shows_up_as_an_interrupted_record_and_battery_wait():
    result = gate.decide("ncbi-disease-ner", ready(on_battery=True, task_record={"status": "STARTED", "pid": 1, "create_time": 1.0}))
    assert result["verdict"] == "HOLD" and "ON_BATTERY" in result["waits"]


def test_a_developed_task_is_skipped_but_a_hold_still_wins():
    assert gate.decide("ncbi-disease-ner", ready(report_exists=True, on_battery=True))["verdict"] == "ALREADY_DEVELOPED"
    assert gate.decide("ncbi-disease-ner", ready(report_exists=True, protocol_sha256="x"))["verdict"] == "HOLD"


def test_run_writes_durable_start_and_exit_records_and_a_failure_record(tmp_path, monkeypatch):
    import json

    import scripts.run_biomedbert_phase1 as runner

    monkeypatch.setattr(gate, "STATE_DIR", tmp_path)
    monkeypatch.setattr(gate, "live_probe", lambda task: ready())
    monkeypatch.setattr(runner, "develop", lambda task: {"chosen_index": 2})
    assert gate.run("ncbi-disease-ner") == 0
    record = json.loads((tmp_path / "ncbi-disease-ner.json").read_text(encoding="utf-8"))
    assert record["status"] == "EXITED" and record["chosen_index"] == 2 and record["pid"] == os.getpid()

    def crash(task):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(runner, "develop", crash)
    with pytest.raises(RuntimeError):
        gate.run("bc5cdr-ner")
    failed = json.loads((tmp_path / "bc5cdr-ner.json").read_text(encoding="utf-8"))
    assert failed["status"] == "FAILED" and "synthetic failure" in failed["error"]
    monkeypatch.setattr(gate, "live_probe", lambda task: ready(on_battery=True))
    assert gate.run("bioscope-cues") == gate.EXIT["WAIT"] and not (tmp_path / "bioscope-cues.json").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows batch semantics")
def test_the_batch_wait_loop_waits_instead_of_falling_through(tmp_path):
    """Regression for the defect found on 27 Nov: ``if cond (a) & b & goto x`` attached ``b`` and the goto to the
    if, so the power wait fell straight through. The queue now puts each command on its own line; this runs that shape."""
    script = tmp_path / "loop.cmd"
    script.write_text("\r\n".join([
        "@echo off", "setlocal enabledelayedexpansion", "set WAITS=0", "set N=0", "call :task X", "exit /b !errorlevel!",
        ":task", ":admit", "set /a N+=1", "if !N! LSS 3 (set R=1) else (set R=0)", "cmd /c exit !R!",
        "if not errorlevel 1 goto onmains", "echo %1 try !N!: waiting", "set /a WAITS+=1",
        "if !WAITS! GEQ 5 (echo limit & exit /b 1)", "goto admit", ":onmains", "echo %1 admitted after !N! tries", "exit /b 0", ""]),
        encoding="ascii")
    result = subprocess.run(["cmd", "/c", str(script)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and "X admitted after 3 tries" in result.stdout and result.stdout.count("waiting") == 2
    broken = tmp_path / "broken.cmd"
    broken.write_text("\r\n".join([
        "@echo off", "setlocal enabledelayedexpansion", "set WAITS=0", "set N=0", ":admit", "set /a N+=1", "cmd /c exit 1",
        "if errorlevel 1 (echo waiting & set /a WAITS+=1 & if !WAITS! GEQ 5 (echo limit & exit /b 1) & goto admit)",
        "echo fell through after !N!", "exit /b 0", ""]), encoding="ascii")
    old = subprocess.run(["cmd", "/c", str(broken)], capture_output=True, text=True, timeout=60)
    assert "fell through after 1" in old.stdout  # the defect itself, kept as evidence of why the shape matters
