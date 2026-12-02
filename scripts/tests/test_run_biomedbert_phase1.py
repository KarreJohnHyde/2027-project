"""Resource admission for BiomedBERT Phase 1 (pure function; no process is inspected or started)."""
from scripts import run_biomedbert_phase1 as driver


def test_a_running_syntax_or_volumetric_trainer_blocks_phase1():
    busy = ["python -m ml_training.gpu_guard --session x -- python -m ml_training.segment --imbalance-arm A1"]
    assert driver.admission(busy, free_gib=12.0, disk_gib=40.0)[0].startswith("TRAINER_RUNNING")
    assert driver.admission(["python artifacts/x/A0-original-trainer/segment.py --resume"], 12.0, 40.0)


def test_memory_and_disk_floors_are_enforced_and_a_quiet_machine_is_admitted():
    assert driver.admission([], free_gib=5.99, disk_gib=40.0) == ["MEMORY_BELOW_6.0_GIB: 5.99"]
    assert driver.admission([], free_gib=12.0, disk_gib=4.0) == ["DISK_BELOW_5.0_GIB: 4.0"]
    assert driver.admission(["code.exe", "python -m pytest"], free_gib=6.0, disk_gib=5.0) == []


def _frozen(tmp_path, monkeypatch, task="ncbi-disease-ner"):
    """A frozen synthetic candidate under a temporary OUT; the encoder is a stub and sealed reads raise."""
    import types

    from ml_training import biomedbert_phase1 as phase1

    monkeypatch.setattr(driver, "OUT", tmp_path)
    monkeypatch.setattr(driver, "THREADS", 1)
    monkeypatch.setattr(driver, "live_admission", lambda: [])
    stub = types.SimpleNamespace(config=types.SimpleNamespace(hidden_size=8))
    monkeypatch.setattr(driver, "_encoder", lambda protocol: (stub, None))

    def sealed_read(*args, **kwargs):
        raise AssertionError("a sealed held-out file was read")

    monkeypatch.setattr(driver, "_documents", sealed_read)
    head = phase1.make_head("linear", 8, len(phase1.tags_for(("DISEASE",))))
    phase1.write_freeze_record(tmp_path / task, task, driver._protocol()[1],
                               {"candidate": {"head": "linear", "learning_rate": 1e-3}, "best_epoch": 1,
                                "selection_micro_f1": 0.5}, head)
    return tmp_path / task


def test_held_out_refuses_before_any_sealed_read_without_the_owners_approval(tmp_path, monkeypatch):
    import pytest

    directory = _frozen(tmp_path, monkeypatch)
    with pytest.raises(PermissionError, match="NO_OWNER_APPROVAL"):
        driver.held_out("ncbi-disease-ner")
    assert not (directory / "held-out-started.json").exists()


def test_recorded_approval_binds_the_reviewed_report_and_is_needed_before_the_sealed_read(tmp_path, monkeypatch):
    import pytest

    directory = _frozen(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="NEEDS_A_DEVELOPMENT_REPORT"):
        driver.record_approval("ncbi-disease-ner", "chat test")
    (directory / "development-report.json").write_text('{"synthetic": true}\n', encoding="utf-8")
    with pytest.raises(SystemExit, match="AND_A_SOURCE"):
        driver.record_approval("ncbi-disease-ner", "  ")
    approval = driver.record_approval("ncbi-disease-ner", "chat test")
    assert approval["approved_by"] == "owner" and approval["approval_source"] == "chat test"
    with pytest.raises(SystemExit, match="already exists"):
        driver.record_approval("ncbi-disease-ner", "chat test")
    # With the approval in place the preflight passes and the stubbed sealed read is reached (and refused here).
    with pytest.raises(AssertionError, match="sealed held-out file was read"):
        driver.held_out("ncbi-disease-ner")
    assert not (directory / "held-out-started.json").exists()  # the marker is only written by the scoring step


def test_the_registered_tasks_are_exactly_the_protocol_tasks():
    import json

    protocol = json.loads(driver.PROTOCOL.read_text(encoding="utf-8"))
    assert tuple(task["task_id"] for task in protocol["tasks"]) == driver.TASKS
