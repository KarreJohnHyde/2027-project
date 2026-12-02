"""Epoch-level recovery for the trainers that had none (owner instruction 2026-11-21): research_2d end to end,
classification_development.train, DevelopmentRun.reopen and the shared helpers. CPU only, synthetic images."""
import csv
import json
import random
from argparse import Namespace

import numpy as np
import pytest
import torch
from PIL import Image
from torch.utils.data import DataLoader, TensorDataset

from ml_training import development_run, research_2d, training_resume
from ml_training import classification_development as cd


def test_random_states_round_trip():
    state = training_resume.rng_state()
    first = (random.random(), float(np.random.rand()), float(torch.rand(1)))
    training_resume.restore_rng(state)
    assert (random.random(), float(np.random.rand()), float(torch.rand(1))) == first


def test_the_test_marker_is_written_once_and_blocks_a_resume(tmp_path):
    training_resume.mark_test_started(tmp_path, {"fold": "holdout"}, scope="holdout")
    with pytest.raises(FileExistsError):
        training_resume.mark_test_started(tmp_path, {"fold": "holdout"}, scope="holdout")
    with pytest.raises(SystemExit, match="RESUME_REFUSED_TEST_ALREADY_STARTED"):
        training_resume.refuse_if_test_started(tmp_path, scope="holdout")
    training_resume.refuse_if_test_started(tmp_path, scope="other")  # another fold is unaffected


def synthetic_classify_samples(tmp_path):
    rows, rng = [], np.random.default_rng(0)
    for index in range(24):
        label = "a" if index % 2 else "b"
        split = "train" if index < 12 else ("val" if index < 18 else "test")
        pixels = (rng.random((16, 16, 3)) * (200 if label == "a" else 60)).astype(np.uint8)
        path = tmp_path / f"img{index}.png"
        Image.fromarray(pixels).save(path)
        rows.append({"path": str(path), "label": label, "split": split, "group_id": f"g{index}"})
    samples = tmp_path / "samples.csv"
    with samples.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    protocol = tmp_path / "protocol.json"
    protocol.write_text('{"status": "DECLARED_BEFORE_RUN"}', encoding="utf-8")
    return samples, protocol


def research_args(samples, protocol, output):
    return ["classify", "--samples", str(samples), "--protocol", str(protocol), "--output", str(output), "--epochs", "3",
            "--batch-size", "4", "--size", "32", "--threads", "1"]


def test_research_2d_resumes_after_an_interruption_without_retraining_or_retesting(tmp_path, monkeypatch):
    samples, protocol = synthetic_classify_samples(tmp_path)
    output = tmp_path / "artifacts/training/run"
    monkeypatch.setattr(research_2d, "ROOT", tmp_path)
    original = research_2d.Recovery.save_epoch

    def interrupt_after_epoch_2(self, fold, state):
        original(self, fold, state)
        if state["epoch"] == 2:
            raise KeyboardInterrupt("simulated shutdown")

    monkeypatch.setattr(research_2d.Recovery, "save_epoch", interrupt_after_epoch_2)
    with pytest.raises(KeyboardInterrupt):
        research_2d.main(research_args(samples, protocol, output))
    assert (output / "resume.pt").is_file() and not (output / "execution.json").exists()
    assert not (output / "holdout-test-started.json").exists()  # interrupted before the test pass
    monkeypatch.setattr(research_2d.Recovery, "save_epoch", original)
    assert research_2d.main(research_args(samples, protocol, output)) == 0
    execution = json.loads((output / "execution.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (output / "epochs.jsonl").read_text(encoding="utf-8").splitlines()]
    epochs = [event["epoch"] for event in events if "epoch" in event and "event" not in event]
    assert execution["execution_status"] == "COMPLETE" and len(execution["resumed_at"]) == 1
    assert epochs == [1, 2, 3]  # epoch 3 only after the resume; nothing retrained
    assert any(event.get("event") == "resumed" and event["resumed_after_epoch"] == 2 for event in events)
    assert (output / "holdout-test-started.json").is_file()


def test_research_2d_never_reruns_a_test_pass_that_had_started(tmp_path, monkeypatch):
    samples, protocol = synthetic_classify_samples(tmp_path)
    output = tmp_path / "artifacts/training/run"
    monkeypatch.setattr(research_2d, "ROOT", tmp_path)
    evaluate = research_2d.evaluate_classifier

    def interrupt_during_test(*args, **kwargs):
        raise KeyboardInterrupt("simulated shutdown during the test pass")

    monkeypatch.setattr(research_2d, "evaluate_classifier", interrupt_during_test)
    with pytest.raises(KeyboardInterrupt):
        research_2d.main(research_args(samples, protocol, output))
    monkeypatch.setattr(research_2d, "evaluate_classifier", evaluate)
    with pytest.raises(SystemExit, match="RESUME_REFUSED_TEST_ALREADY_STARTED"):
        research_2d.main(research_args(samples, protocol, output))


def test_research_2d_refuses_a_resume_with_different_settings(tmp_path, monkeypatch):
    samples, protocol = synthetic_classify_samples(tmp_path)
    output = tmp_path / "artifacts/training/run"
    monkeypatch.setattr(research_2d, "ROOT", tmp_path)
    original = research_2d.Recovery.save_epoch

    def interrupt(self, fold, state):
        original(self, fold, state)
        raise KeyboardInterrupt

    monkeypatch.setattr(research_2d.Recovery, "save_epoch", interrupt)
    with pytest.raises(KeyboardInterrupt):
        research_2d.main(research_args(samples, protocol, output))
    monkeypatch.setattr(research_2d.Recovery, "save_epoch", original)
    with pytest.raises(SystemExit, match="different settings"):
        research_2d.main(research_args(samples, protocol, output)[:-2] + ["--threads", "2"])


def test_a_sample_missing_an_evaluable_class_has_undefined_macro_metrics_not_a_crash():
    # Regression (found 2026-11-21 by the resume test): a bootstrap resample without any image of an evaluable class
    # put None into the sensitivity list and crashed np.mean after the one permitted test pass.
    classes = ["a", "b"]
    result = research_2d.class_metrics(np.array([0, 0, 0]), np.array([0, 1, 0]), classes, {"a", "b"})
    assert result["balanced_accuracy"] is None and result["macro_f1"] is None
    assert result["per_class"]["b"]["support"] == 0 and result["per_class"]["b"]["sensitivity"] is None
    full = research_2d.class_metrics(np.array([0, 1, 1]), np.array([0, 1, 0]), classes, {"a", "b"})
    assert full["balanced_accuracy"] == pytest.approx(0.75) and full["macro_f1"] is not None


class LogOnly:
    def log(self, **values):
        pass


def test_classifier_training_continues_from_its_saved_epoch():
    torch.manual_seed(0)
    images, labels = torch.randn(16, 3, 32, 32), torch.tensor([0, 1] * 8)
    loaders = {"train": DataLoader(TensorDataset(images, labels), batch_size=4, shuffle=True),
               "val": DataLoader(TensorDataset(images[:8], labels[:8]), batch_size=4)}
    args = Namespace(epochs=3, lr=1e-3, weight_decay=1e-4, initialization="random")
    saved = []
    full = cd.train("resnet18", loaders, 2, args, torch.device("cpu"), LogOnly(), None, checkpoint=lambda state: saved.append(
        {key: (value.copy() if isinstance(value, (dict, list)) else value) for key, value in state.items()}))
    assert [record["epoch"] for record in full["history"]] == [1, 2, 3] and [state["epoch"] for state in saved] == [1, 2, 3]
    resumed = cd.train("resnet18", loaders, 2, args, torch.device("cpu"), LogOnly(), None, resume=saved[0])
    assert [record["epoch"] for record in resumed["history"]] == [1, 2, 3]  # epoch 1 restored, epochs 2-3 trained
    assert resumed["history"][0] == full["history"][0]


@pytest.fixture
def isolated_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(development_run, "ROOT", tmp_path)
    monkeypatch.setattr(development_run, "require_training_authorization", lambda *args: None)
    (tmp_path / "artifacts").mkdir()
    return tmp_path / "artifacts" / "development" / "run"


def test_a_development_run_reopens_only_for_identical_settings_before_the_test(isolated_runs):
    config = {"epochs": 3, "output": isolated_runs, "device": "cpu"}
    first = development_run.DevelopmentRun("model_x", "task_x", config, isolated_runs)
    reopened = development_run.DevelopmentRun.reopen("model_x", "task_x", config, isolated_runs)
    assert reopened.run_id == first.run_id and reopened.directory == first.directory
    with pytest.raises(ValueError, match="RESUME_CONFIGURATION_DIFFERS"):
        development_run.DevelopmentRun.reopen("model_x", "task_x", {**config, "epochs": 4}, isolated_runs)
    training_resume.mark_test_started(isolated_runs, {})
    with pytest.raises(ValueError, match="RESUME_REFUSED_TEST_ALREADY_STARTED"):
        development_run.DevelopmentRun.reopen("model_x", "task_x", config, isolated_runs)


def test_a_finished_development_run_is_not_reopened(isolated_runs):
    config = {"epochs": 3}
    run = development_run.DevelopmentRun("model_x", "task_x", config, isolated_runs)
    run.save_checkpoint({"weights": 1})
    with pytest.raises(ValueError, match="RUN_ALREADY_FINISHED_TRAINING"):
        development_run.DevelopmentRun.reopen("model_x", "task_x", config, isolated_runs)

def test_run_lock_refuses_a_second_writer_and_allows_recovery(tmp_path):
    lock = training_resume.training_run_lock
    with lock(tmp_path / "run"):
        with pytest.raises(PermissionError, match="TRAINING_RUN_ALREADY_OWNED"):
            with lock(tmp_path / "run"):
                pytest.fail("second writer acquired the lock")
    with lock(tmp_path / "run"):
        pass
