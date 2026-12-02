"""Fault paths of volumetric resume (synthetic fixture, CPU, no real data): a resume state written for other settings,
a corrupted resume state and an attempt to overwrite a preserved snapshot must all stop the run before anything changes.

Complements test_volumetric_resume_reproducibility.py (exact interrupted-versus-uninterrupted equality, legacy
migration, a tampered state with a preservation record, best-checkpoint preservation). Helpers are repeated here so
this file does not depend on that one.
"""
import hashlib
import json

import pytest

from ml_training import volumetric_multichannel as trainer


class Interrupted(Exception):
    pass


def make_config(manifest, output, **change):
    return trainer.Config(manifest, output, "synthetic_resume_faults", ("A", "B"), device="cpu", epochs=4,
                          iterations_per_epoch=2, batch_size=2, patch_size=(16, 16, 8), init_filters=8, blocks_down=(1, 1),
                          blocks_up=(1,), validate_every=2, workers=0, amp=False, target_spacing=(2, 2, 2), sw_batch_size=1,
                          class_weights=(0.1, 4), development_only=True, allow_synthetic_test_fixture=True, **change)


@pytest.fixture(scope="module")
def manifest(tmp_path_factory):
    return trainer.create_synthetic_fixture(tmp_path_factory.mktemp("fixture"))


@pytest.fixture
def stopped_run(manifest, tmp_path, monkeypatch):
    """A run interrupted right after epoch 2's resume.pt was written and logged."""
    output = tmp_path / "run"
    real = trainer._log_preservation

    def log_then_stop(output_dir, record):
        result = real(output_dir, record)
        if record.get("reason") == "RESUME_WRITTEN" and record["epoch"] == 2:
            raise Interrupted
        return result

    with monkeypatch.context() as patch:
        patch.setattr(trainer, "_log_preservation", log_then_stop)
        with pytest.raises(Interrupted):
            trainer.run_training(make_config(manifest, output))
    return output


def snapshot(output):
    """Every file under the run directory with its SHA-256."""
    return {path.relative_to(output).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(output.rglob("*")) if path.is_file()}


def resumed_from(output):
    log = output / "history" / "preservation.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines() if '"STATE_RESUMED_FROM"' in line]


def test_a_resume_state_written_for_other_settings_is_refused_before_anything_changes(manifest, stopped_run):
    before = snapshot(stopped_run)
    with pytest.raises(SystemExit, match=r"written for different settings \(.*learning_rate"):
        trainer.run_training(make_config(manifest, stopped_run, learning_rate=0.0123))
    assert snapshot(stopped_run) == before
    assert resumed_from(stopped_run) == []


def test_a_corrupted_resume_state_fails_closed_and_is_left_untouched(manifest, stopped_run):
    state = stopped_run / "resume.pt"
    state.write_bytes(state.read_bytes()[: state.stat().st_size // 2])  # a write cut off halfway
    before = snapshot(stopped_run)
    # torch.load inside load_resume rejects the cut-off archive (RuntimeError), before any state is restored or preserved.
    with pytest.raises(RuntimeError, match="zip archive"):
        trainer.run_training(make_config(manifest, stopped_run))
    assert snapshot(stopped_run) == before
    assert resumed_from(stopped_run) == []


def test_a_preserved_snapshot_is_never_overwritten_with_different_bytes(tmp_path):
    first, second = tmp_path / "first.pt", tmp_path / "second.pt"
    first.write_bytes(b"epoch-30 best")
    second.write_bytes(b"epoch-35 best")
    output = tmp_path / "run"
    output.mkdir()
    trainer._preserve(output, first, "best-epoch-030.pt", "BEST_CHECKPOINT_REPLACED", 30)
    kept = (output / "history" / "best-epoch-030.pt").read_bytes()
    with pytest.raises(SystemExit, match="PRESERVED_FILE_WOULD_CHANGE"):
        trainer._preserve(output, second, "best-epoch-030.pt", "BEST_CHECKPOINT_REPLACED", 30)
    assert (output / "history" / "best-epoch-030.pt").read_bytes() == kept == b"epoch-30 best"
    # Preserving the same bytes again is harmless and logged once more.
    trainer._preserve(output, first, "best-epoch-030.pt", "BEST_CHECKPOINT_REPLACED", 30)
    lines = (output / "history" / "preservation.jsonl").read_text().splitlines()
    assert len(lines) == 2 and all(json.loads(line)["sha256"] == hashlib.sha256(kept).hexdigest() for line in lines)
    assert not list((output / "history").glob("*.tmp"))
