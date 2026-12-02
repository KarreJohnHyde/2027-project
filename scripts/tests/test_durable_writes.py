"""Power-loss durability of the two records every recovery depends on: resume.pt and the guard's session.json.

Synthetic files only. A power-off can come between any two writes; each test simulates the write failing midway and
checks that the previous record survives intact rather than a truncated one.
"""
import json
import os

import pytest

from ml_training import common, gpu_guard


RESUME_FILES = {"resume.pt", "resume.pt.manifest.json", "resume.pt.previous"}


def test_save_resume_flushes_the_new_state_to_disk_before_it_replaces_the_old(tmp_path, monkeypatch):
    path, calls = tmp_path / "resume.pt", []
    real_fsync, real_replace = os.fsync, os.replace
    monkeypatch.setattr(os, "fsync", lambda fd: (calls.append(("fsync", None)), real_fsync(fd))[1])
    monkeypatch.setattr(os, "replace", lambda a, b: (calls.append(("replace", os.fspath(b))), real_replace(a, b))[1])
    common.save_resume(path, {"run": 1}, {"epoch": 3})
    publish = calls.index(("replace", os.fspath(path)))
    assert ("fsync", None) in calls[:publish]  # the new state reached the disk before it became resume.pt
    assert common.load_resume(path, {"run": 1})["epoch"] == 3
    assert {p.name for p in tmp_path.iterdir()} <= RESUME_FILES  # no temporary file left behind


def test_a_failed_resume_write_keeps_the_previous_epoch_state(tmp_path, monkeypatch):
    path = tmp_path / "resume.pt"
    common.save_resume(path, {"run": 1}, {"epoch": 3})
    monkeypatch.setattr(common.torch, "save", lambda *a, **k: (_ for _ in ()).throw(OSError("power lost mid-write")))
    with pytest.raises(OSError):
        common.save_resume(path, {"run": 1}, {"epoch": 4})
    assert common.load_resume(path, {"run": 1})["epoch"] == 3
    assert {p.name for p in tmp_path.iterdir()} <= RESUME_FILES


def test_load_resume_refuses_bytes_that_differ_from_what_was_written_and_never_falls_back_silently(tmp_path):
    from ml_training import durable_checkpoint as dc

    path = tmp_path / "resume.pt"
    common.save_resume(path, {"run": 1}, {"epoch": 3})
    common.save_resume(path, {"run": 1}, {"epoch": 4})
    data = bytearray(path.read_bytes())
    data[-30] ^= 0xFF
    path.write_bytes(bytes(data))
    with pytest.raises(Exception):  # unloadable, or loadable but not the recorded bytes: refused either way
        common.load_resume(path, {"run": 1}, verify_manifest=True)
    dc.recover_previous_generation(path, reason="synthetic corruption", actor="test")  # explicit, recorded
    assert common.load_resume(path, {"run": 1}, verify_manifest=True)["epoch"] == 3


def test_a_loadable_file_with_other_bytes_is_refused_only_when_verification_is_requested(tmp_path):
    import torch

    path = tmp_path / "resume.pt"
    common.save_resume(path, {"run": 1}, {"epoch": 3})
    torch.save({"identity": {"run": 1}, "epoch": 99}, path)  # loadable, but not what save_resume wrote
    from ml_training.durable_checkpoint import CheckpointError

    with pytest.raises(CheckpointError, match="CHECKPOINT_HASH_MISMATCH"):
        common.load_resume(path, {"run": 1}, verify_manifest=True)
    assert common.load_resume(path, {"run": 1})["epoch"] == 99  # default: the earlier behaviour, unchanged


def test_a_session_record_interrupted_mid_write_leaves_the_previous_record_not_a_truncated_one(tmp_path, monkeypatch):
    path = tmp_path / "session.json"
    gpu_guard.durable_write(path, {"status": "RUNNING_OR_INTERRUPTED"})

    def dump_then_fail(value, handle, **kwargs):
        handle.write('{"status": "EXI')  # part of the new record reaches the file, then the power goes
        raise OSError("power lost mid-write")

    monkeypatch.setattr(gpu_guard.json, "dump", dump_then_fail)
    with pytest.raises(OSError):
        gpu_guard.durable_write(path, {"status": "EXITED", "exit_code": 0})
    assert json.loads(path.read_text(encoding="utf-8")) == {"status": "RUNNING_OR_INTERRUPTED"}


def test_a_session_record_is_replaced_whole_and_retries_while_a_reader_holds_it(tmp_path, monkeypatch):
    path = tmp_path / "session.json"
    gpu_guard.durable_write(path, {"status": "RUNNING_OR_INTERRUPTED"})
    real_replace, attempts = os.replace, []

    def busy_twice(source, target):
        attempts.append(1)
        if len(attempts) <= 2:
            raise PermissionError("another process has the file open")  # Windows refuses to replace an open file
        return real_replace(source, target)

    monkeypatch.setattr(gpu_guard.os, "replace", busy_twice)
    monkeypatch.setattr(gpu_guard.time, "sleep", lambda seconds: None)
    gpu_guard.durable_write(path, {"status": "EXITED", "exit_code": 0})
    assert len(attempts) == 3 and json.loads(path.read_text(encoding="utf-8"))["status"] == "EXITED"
    assert [p.name for p in tmp_path.iterdir()] == ["session.json"]
