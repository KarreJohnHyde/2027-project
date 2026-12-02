"""Durable checkpoint generations under simulated failures (synthetic tensors only; nothing real is interrupted)."""
import errno
import json
import os
import stat

import pytest
import torch

from ml_training import durable_checkpoint as dc


def state(epoch):
    return {"identity": {"run": "synthetic"}, "epoch": epoch, "model": {"w": torch.full((4,), float(epoch))}}


def epoch_of(path):
    return dc.torch_load_trusted(path)["epoch"]


def only_expected_files(directory, extra=()):
    names = {p.name for p in directory.iterdir()}
    return names - {"ckpt.pt", "ckpt.pt.previous", "ckpt.pt.manifest.json", *extra}


@pytest.fixture
def two_generations(tmp_path):
    path = tmp_path / "ckpt.pt"
    dc.write_checkpoint(path, state(1), required_keys=("identity",))
    dc.write_checkpoint(path, state(2), required_keys=("identity",))
    return path


def test_generations_are_verified_and_the_previous_one_is_kept(two_generations):
    path = two_generations
    assert epoch_of(path) == 2 and epoch_of(dc.previous_path(path)) == 1
    result = dc.verify(path)
    assert result["state"] == "VALID" and result["generation"] == "current" and result["previous"] == "VALID"
    manifest = dc.read_manifest(path)
    assert manifest["pending"] is None and manifest["current"]["sha256"] == dc.sha256_file(path)
    assert manifest["previous"]["sha256"] == dc.sha256_file(dc.previous_path(path))
    assert not only_expected_files(path.parent)


@pytest.mark.parametrize("failure", ["interrupted_serialisation", "disk_full", "permission"])
def test_a_failed_serialisation_leaves_the_last_good_generation_and_no_temporary(two_generations, monkeypatch, failure):
    path = two_generations
    before = {p.name: dc.sha256_file(p) for p in path.parent.iterdir()}
    error = {"interrupted_serialisation": OSError("power lost"), "disk_full": OSError(errno.ENOSPC, "No space left on device"),
             "permission": PermissionError("access denied")}[failure]

    def failing_save(payload, target):
        target.write_bytes(b"PK\x03\x04 partial")  # some bytes reach the temporary file first
        raise error

    monkeypatch.setattr(torch, "save", failing_save)
    with pytest.raises(OSError):
        dc.write_checkpoint(path, state(3))
    assert {p.name: dc.sha256_file(p) for p in path.parent.iterdir()} == before
    assert dc.verify(path)["state"] == "VALID" and epoch_of(path) == 2


def test_a_partial_or_invalid_new_checkpoint_is_never_published(two_generations, monkeypatch):
    path = two_generations
    with pytest.raises(dc.CheckpointError, match="CHECKPOINT_VALIDATION_FAILED"):
        dc.write_checkpoint(path, {"epoch": 3}, required_keys=("identity",))
    real_save = torch.save
    monkeypatch.setattr(torch, "save", lambda payload, target: (real_save(payload, target),
                                                                target.write_bytes(target.read_bytes()[:40]))[0])
    with pytest.raises(Exception):  # the truncated temporary file fails to reload
        dc.write_checkpoint(path, state(3))
    assert epoch_of(path) == 2 and dc.verify(path)["state"] == "VALID" and not only_expected_files(path.parent)


def test_a_failed_atomic_replacement_keeps_the_old_current_which_still_verifies(two_generations, monkeypatch):
    path = two_generations
    real_replace = os.replace
    monkeypatch.setattr(dc.time, "sleep", lambda seconds: None)

    def refuse_publish(source, target):
        if os.fspath(target) == os.fspath(path):
            raise PermissionError("destination held open by another process")
        return real_replace(source, target)

    monkeypatch.setattr(os, "replace", refuse_publish)
    with pytest.raises(PermissionError):
        dc.write_checkpoint(path, state(3))
    monkeypatch.setattr(os, "replace", real_replace)
    assert epoch_of(path) == 2 and dc.verify(path)["state"] == "VALID"
    assert dc.read_manifest(path)["pending"] is not None  # the unpublished generation is recorded, not trusted
    assert not only_expected_files(path.parent)


def test_a_missing_temporary_file_at_publish_fails_without_touching_the_current(two_generations, monkeypatch):
    path = two_generations
    real_replace = os.replace

    def lose_temporary(source, target):
        if os.fspath(target) == os.fspath(path):
            os.unlink(source)
        return real_replace(source, target)

    monkeypatch.setattr(os, "replace", lose_temporary)
    with pytest.raises(FileNotFoundError):
        dc.write_checkpoint(path, state(3))
    monkeypatch.setattr(os, "replace", real_replace)
    assert epoch_of(path) == 2 and dc.verify(path)["state"] == "VALID"


def test_a_crash_after_publishing_but_before_the_manifest_is_finalised_still_verifies(two_generations, monkeypatch):
    path = two_generations
    real_write, calls = dc.write_json_durably, []

    def crash_on_finalise(target, value):
        calls.append(value)
        if len(calls) == 2:
            raise OSError("power lost before the manifest was finalised")
        return real_write(target, value)

    monkeypatch.setattr(dc, "write_json_durably", crash_on_finalise)
    with pytest.raises(OSError):
        dc.write_checkpoint(path, state(3))
    result = dc.verify(path)
    assert epoch_of(path) == 3 and result["state"] == "VALID" and result["generation"] == "pending"


def test_corrupted_metadata_fails_closed_for_reading_and_writing(two_generations):
    path = two_generations
    dc.manifest_path(path).write_text("{not json", encoding="utf-8")
    assert dc.verify(path)["state"] == "MANIFEST_CORRUPT"
    with pytest.raises(dc.CheckpointError, match="CHECKPOINT_MANIFEST_CORRUPT"):
        dc.require_valid(path)
    with pytest.raises(dc.CheckpointError, match="MANIFEST_CORRUPT"):
        dc.write_checkpoint(path, state(3))
    assert epoch_of(path) == 2


def test_a_hash_mismatch_is_detected_and_recovery_from_the_previous_generation_is_explicit_and_recorded(two_generations):
    path = two_generations
    data = bytearray(path.read_bytes())
    data[-30] ^= 0xFF  # one flipped byte: the file may still load, but it is not what was written
    path.write_bytes(bytes(data))
    result = dc.verify(path)
    assert result["state"] == "HASH_MISMATCH" and result["previous"] == "VALID"
    with pytest.raises(dc.CheckpointError, match="CHECKPOINT_HASH_MISMATCH"):
        dc.require_valid(path)
    with pytest.raises(dc.CheckpointError, match="REASON"):
        dc.recover_previous_generation(path, reason=" ", actor="test")
    record = dc.recover_previous_generation(path, reason="synthetic corruption", actor="test")
    assert epoch_of(path) == 1 and dc.verify(path)["state"] == "VALID"
    rejected = path.parent / record["rejected_file"]
    assert rejected.read_bytes() == bytes(data)  # the corrupt file is kept as evidence
    assert dc.read_manifest(path)["recoveries"][-1]["reason"] == "synthetic corruption"


def test_a_write_over_a_corrupt_current_keeps_it_as_evidence_not_as_the_previous_generation(two_generations):
    path = two_generations
    good_previous = dc.sha256_file(dc.previous_path(path))
    path.write_bytes(b"garbage")
    dc.write_checkpoint(path, state(3))
    assert epoch_of(path) == 3 and dc.sha256_file(dc.previous_path(path)) == good_previous
    manifest = dc.read_manifest(path)
    assert manifest["rejected"][-1]["reason"] == "HASH_MISMATCH_AT_WRITE"
    assert (path.parent / manifest["rejected"][-1]["file"]).read_bytes() == b"garbage"


def test_no_recovery_without_a_verified_previous_generation(tmp_path):
    path = tmp_path / "ckpt.pt"
    dc.write_checkpoint(path, state(1))
    with pytest.raises(dc.CheckpointError, match="NO_VERIFIED_PREVIOUS_GENERATION"):
        dc.recover_previous_generation(path, reason="x", actor="test")


def test_a_checkpoint_written_before_this_module_stays_loadable_and_becomes_the_previous_generation(tmp_path):
    path = tmp_path / "ckpt.pt"
    torch.save(state(1), path)
    assert dc.verify(path)["state"] == "NO_MANIFEST" and dc.require_valid(path)["state"] == "NO_MANIFEST"
    dc.write_checkpoint(path, state(2))
    assert epoch_of(dc.previous_path(path)) == 1 and dc.verify(path)["previous"] == "VALID"


def test_orphaned_temporaries_are_listed_and_removed_only_on_request_and_only_when_old(two_generations):
    path = two_generations
    orphan = path.with_name(f".{path.name}.999.deadbeef.tmp")
    orphan.write_bytes(b"half")
    assert dc.orphaned_temporaries(path) == [orphan]
    assert dc.verify(path)["state"] == "VALID"  # an orphan is never mistaken for a checkpoint
    assert dc.discard_orphaned_temporaries(path) == [] and orphan.exists()  # recent: perhaps a live writer
    assert dc.discard_orphaned_temporaries(path, older_than_s=0) == [orphan.name] and not orphan.exists()


def test_milestones_are_write_once_read_only_idempotent_for_identical_files_and_logged(tmp_path):
    milestones = tmp_path / "milestones"
    first = dc.save_milestone(milestones, "best-epoch-020.pt", state(20), metadata={"epoch": 20})
    target = milestones / "best-epoch-020.pt"
    assert first["status"] == "PRESERVED" and not os.stat(target).st_mode & stat.S_IWRITE
    # torch.save embeds a per-save id, so even the same payload is different bytes: refused, never replaced.
    with pytest.raises(dc.CheckpointError, match="MILESTONE_EXISTS_WITH_DIFFERENT_BYTES"):
        dc.save_milestone(milestones, "best-epoch-020.pt", state(20))
    assert dc.sha256_file(target) == first["sha256"]
    # Preserving an existing file is byte-exact, so preserving the same file again is an idempotent no-op.
    source = tmp_path / "model.pt"
    torch.save(state(30), source)
    kept = dc.preserve_milestone(source, milestones, "best-epoch-030.pt")
    assert dc.preserve_milestone(source, milestones, "best-epoch-030.pt")["status"] == "ALREADY_PRESERVED"
    torch.save(state(31), source)
    with pytest.raises(dc.CheckpointError, match="MILESTONE_EXISTS_WITH_DIFFERENT_BYTES"):
        dc.preserve_milestone(source, milestones, "best-epoch-030.pt")
    assert epoch_of(milestones / "best-epoch-030.pt") == 30
    log = [json.loads(line) for line in (milestones / dc.MILESTONE_LOG).read_text().splitlines()]
    assert [entry["sha256"] for entry in log] == [first["sha256"], kept["sha256"]]
    assert [p.name for p in milestones.iterdir() if p.name.endswith(".tmp")] == []
