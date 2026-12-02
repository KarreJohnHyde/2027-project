"""Interrupted versus uninterrupted volumetric training on a synthetic fixture (CPU, no real data, no test split).

A run stopped after epoch 2 and resumed must reproduce an uninterrupted run exactly: the patches it draws (global index
and content), training losses, learning rates, validation results and final parameters. Also covered: a stop between
writing resume.pt and logging it, multiple interruptions across a schema-1 migration, a tampered resume.pt
(refused, untouched), and preservation of a replaced best checkpoint.
"""
import hashlib
import json

import pytest
import torch

from ml_training import volumetric_multichannel as trainer


class Interrupted(Exception):
    pass


def make_config(manifest, output, **change):
    return trainer.Config(manifest, output, "synthetic_resume", ("A", "B"), device="cpu", epochs=4, iterations_per_epoch=2,
                          batch_size=2, patch_size=(16, 16, 8), init_filters=8, blocks_down=(1, 1), blocks_up=(1,),
                          validate_every=2, workers=0, amp=False, target_spacing=(2, 2, 2), sw_batch_size=1,
                          class_weights=(0.1, 4), development_only=True, allow_synthetic_test_fixture=True, **change)


@pytest.fixture(scope="module")
def manifest(tmp_path_factory):
    return trainer.create_synthetic_fixture(tmp_path_factory.mktemp("fixture"))


@pytest.fixture
def drawn(monkeypatch):
    """Every training patch drawn: (global stream index, content hash)."""
    seen = []
    original = trainer.PatchStream.__getitem__

    def recording(self, index):
        image, mask = original(self, index)
        digest = hashlib.sha256(image.numpy().tobytes() + mask.numpy().tobytes()).hexdigest()[:16]
        seen.append((int(index) + self.offset, digest))
        return image, mask

    monkeypatch.setattr(trainer.PatchStream, "__getitem__", recording)
    return seen


def stop_after_epoch(monkeypatch, epoch, before_log=False):
    """Interrupt right after the epoch's resume.pt is written: after its hash is logged, or (before_log) in between."""
    if before_log:
        real = trainer.save_resume

        def save_then_stop(path, identity, state):
            real(path, identity, state)
            if state["epoch"] == epoch:
                raise Interrupted
        monkeypatch.setattr(trainer, "save_resume", save_then_stop)
    else:
        real = trainer._log_preservation

        def log_then_stop(output_dir, record):
            result = real(output_dir, record)
            if record.get("reason") == "RESUME_WRITTEN" and record["epoch"] == epoch:
                raise Interrupted
            return result
        monkeypatch.setattr(trainer, "_log_preservation", log_then_stop)


def final_state(output):
    return torch.load(output / "resume.pt", map_location="cpu", weights_only=True)  # stays loadable without arbitrary unpickling


def test_generator_states_round_trip_through_a_weights_only_resume_file(tmp_path):
    import random

    import numpy as np
    torch.manual_seed(5), np.random.seed(5), random.seed(5)
    torch.save({"rng": trainer.rng_state()}, tmp_path / "state.pt")
    expected = (torch.rand(3), np.random.rand(3), random.random())
    torch.manual_seed(9), np.random.seed(9), random.seed(9)
    trainer.restore_rng(torch.load(tmp_path / "state.pt", weights_only=True)["rng"])
    assert torch.equal(torch.rand(3), expected[0]) and np.array_equal(np.random.rand(3), expected[1]) and random.random() == expected[2]


def summary(execution):
    return [{key: record.get(key) for key in ("epoch", "mean_train_loss", "learning_rate", "validation_mean_case_macro_dice",
                                               "validation_per_structure_dice", "validation_selection_score")}
            for record in execution["epochs"]]


@pytest.fixture(scope="module")
def uninterrupted(manifest, tmp_path_factory):
    seen = []
    original = trainer.PatchStream.__getitem__

    def recording(self, index):
        image, mask = original(self, index)
        seen.append((int(index) + self.offset, hashlib.sha256(image.numpy().tobytes() + mask.numpy().tobytes()).hexdigest()[:16]))
        return image, mask

    trainer.PatchStream.__getitem__ = recording
    try:
        output = tmp_path_factory.mktemp("uninterrupted")
        execution = trainer.run_training(make_config(manifest, output))
    finally:
        trainer.PatchStream.__getitem__ = original
    return {"output": output, "execution": execution, "drawn": seen}


@pytest.mark.parametrize("before_log", [False, True])
def test_a_resumed_run_reproduces_the_uninterrupted_run_exactly(manifest, tmp_path, monkeypatch, drawn, uninterrupted, before_log):
    output = tmp_path / "run"
    with monkeypatch.context() as stop:
        stop_after_epoch(stop, 2, before_log)
        with pytest.raises(Interrupted):
            trainer.run_training(make_config(manifest, output))
    first_part = list(drawn)
    execution = trainer.run_training(make_config(manifest, output))
    assert execution["resumed_from_epoch"] == 2 and execution["reproducibility"]["generators_restored"] is True
    assert execution["reproducibility"]["patch_stream_offset"] == 2 * 2 * 2  # 2 epochs x 2 iterations x batch 2
    assert len(uninterrupted["drawn"]) == 16 and len(first_part) == 8  # 4 epochs x 2 iterations x batch 2; stop after 2
    assert drawn == uninterrupted["drawn"] and first_part == uninterrupted["drawn"][:8]  # same patches, same order
    assert summary(execution) == summary(uninterrupted["execution"])  # losses, learning rates, validation, exactly
    resumed, straight = final_state(output), final_state(uninterrupted["output"])
    assert resumed["model"].keys() == straight["model"].keys()
    assert all(torch.equal(resumed["model"][k], straight["model"][k]) for k in straight["model"])
    assert all(torch.equal(resumed["best_state"][k], straight["best_state"][k]) for k in straight["best_state"])
    log = [json.loads(line) for line in (output / "history/preservation.jsonl").read_text().splitlines()]
    resumed_from = [r for r in log if r["reason"] == "STATE_RESUMED_FROM"]
    assert len(resumed_from) == 1 and resumed_from[0]["epoch"] == 2
    assert hashlib.sha256((output / resumed_from[0]["file"]).read_bytes()).hexdigest() == resumed_from[0]["sha256"]
    assert any(r["reason"] == "RESUME_WRITE_NOT_LOGGED_BEFORE_STOP" for r in log) == before_log


def write_schema_1_fixture(manifest, output, monkeypatch):
    with monkeypatch.context() as stop:
        stop_after_epoch(stop, 2)
        with pytest.raises(Interrupted):
            trainer.run_training(make_config(manifest, output))
    state = final_state(output)
    for key in ("resume_schema", "rng", "patch_stream"):
        state.pop(key)
    torch.save(state, output / "resume.pt")
    (output / "history/preservation.jsonl").unlink()  # a schema-1 run had no preservation log


def test_a_schema_1_resume_keeps_its_own_rule(manifest, tmp_path, monkeypatch):
    output = tmp_path / "run"
    write_schema_1_fixture(manifest, output, monkeypatch)
    execution = trainer.run_training(make_config(manifest, output))
    record = execution["reproducibility"]
    assert record["legacy_resume"] is True and record["generators_restored"] is False
    assert record["patch_stream_seed"] == 20261105 + 3 - 1 and record["patch_stream_offset"] == 0
    assert [r["epoch"] for r in execution["epochs"]] == [1, 2, 3, 4]


def test_second_interruption_continues_the_migrated_patch_stream(manifest, tmp_path, monkeypatch, drawn):
    straight_dir, interrupted_dir = tmp_path / "straight", tmp_path / "interrupted"
    write_schema_1_fixture(manifest, straight_dir, monkeypatch)
    drawn.clear()
    straight = trainer.run_training(make_config(manifest, straight_dir))
    straight_draws = list(drawn)

    write_schema_1_fixture(manifest, interrupted_dir, monkeypatch)
    config = make_config(manifest, interrupted_dir)
    per_epoch = config.iterations_per_epoch * config.batch_size
    drawn.clear()
    with monkeypatch.context() as stop:
        stop_after_epoch(stop, 3)
        with pytest.raises(Interrupted):
            trainer.run_training(config)
    migrated_state = final_state(interrupted_dir)
    assert migrated_state["resume_schema"] == trainer.RESUME_SCHEMA
    assert migrated_state["patch_stream"] == {"seed": config.seed + 2, "next_index": per_epoch, "per_epoch": per_epoch}
    assert len(drawn) == per_epoch
    continued = trainer.run_training(config)
    assert continued["reproducibility"]["patch_stream_seed"] == config.seed + 2
    assert continued["reproducibility"]["patch_stream_offset"] == per_epoch
    assert [index for index, _ in drawn] == list(range(2 * per_epoch))
    assert drawn == straight_draws
    assert summary(continued) == summary(straight)
    expected, actual = final_state(straight_dir), final_state(interrupted_dir)
    assert actual["patch_stream"] == expected["patch_stream"] == {
        "seed": config.seed + 2, "next_index": 2 * per_epoch, "per_epoch": per_epoch}
    for state in ("model", "best_state"):
        assert actual[state].keys() == expected[state].keys()
        assert all(torch.equal(actual[state][key], expected[state][key]) for key in expected[state])


def test_a_resume_state_that_is_not_the_one_last_written_is_refused_and_left_untouched(manifest, tmp_path, monkeypatch):
    output = tmp_path / "run"
    with monkeypatch.context() as stop:
        stop_after_epoch(stop, 2)
        with pytest.raises(Interrupted):
            trainer.run_training(make_config(manifest, output))
    state = final_state(output)
    state["best_score"] = 0.999  # altered after it was written
    torch.save(state, output / "resume.pt")
    altered = hashlib.sha256((output / "resume.pt").read_bytes()).hexdigest()
    with pytest.raises(SystemExit, match="RESUME_STATE_DOES_NOT_MATCH_PRESERVATION_RECORD"):
        trainer.run_training(make_config(manifest, output))
    assert hashlib.sha256((output / "resume.pt").read_bytes()).hexdigest() == altered


def test_a_replaced_best_checkpoint_is_preserved_with_its_hash(manifest, tmp_path, monkeypatch):
    scores = iter([0.2, 0.6])  # validations at epochs 2 and 4: the second replaces the first
    monkeypatch.setattr(trainer, "selection_score", lambda *args: next(scores))
    output = tmp_path / "run"
    first_best = {}
    real_save = torch.save

    def remember_first_best(obj, path, *args, **kwargs):
        real_save(obj, path, *args, **kwargs)
        if str(path).endswith("best.pt") and not first_best:
            first_best["sha256"] = hashlib.sha256(open(path, "rb").read()).hexdigest()

    monkeypatch.setattr(trainer.torch, "save", remember_first_best)
    trainer.run_training(make_config(manifest, output))
    log = [json.loads(line) for line in (output / "history/preservation.jsonl").read_text().splitlines()]
    replaced = [r for r in log if r["reason"] == "BEST_CHECKPOINT_REPLACED"]
    assert [r["epoch"] for r in replaced] == [2] and replaced[0]["sha256"] == first_best["sha256"]
    assert hashlib.sha256((output / "history/best-epoch-002.pt").read_bytes()).hexdigest() == first_best["sha256"]
    assert sum(r["reason"] == "RESUME_WRITTEN" for r in log) == 4
