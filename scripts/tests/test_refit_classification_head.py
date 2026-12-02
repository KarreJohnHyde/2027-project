"""Development selection, portable heads and held-out image exclusion regressions."""
import csv
import json
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image

from ml_training import classify
from ml_training import refit_classification_head as trainer
from ml_training.common import sha256_file


def test_train_only_scaling_and_portable_head_logits_match_selection():
    rng = np.random.default_rng(13)
    training = rng.normal(size=(60, 4))
    labels = np.argmax(training[:, :3], axis=1)
    validation = rng.normal(size=(18, 4)) + 5
    truth = np.argmax(validation[:, :3], axis=1)
    weights, bias, evidence = trainer.fit_heads(np.vstack([training, validation]), np.r_[labels, truth], 60, 3)
    assert evidence["training_mean"] == pytest.approx(training.mean(0))
    assert evidence["test_used_for_selection"] is False
    logits = validation @ weights.T + bias
    selected = evidence["selected"]
    assert float(np.mean(logits.argmax(1) == truth)) == selected["validation_accuracy"]


def test_leakage_is_detected_across_the_entire_manifest_before_filtering():
    rows = [{"entry": "a", "path": "a.png", "split": "train", "group_id": "same", "label": "a"},
            {"entry": "b", "path": "b.png", "split": "test", "group_id": "same", "label": "held_out"}]
    with pytest.raises(ValueError, match="CROSS_SPLIT_GROUP_LEAKAGE"):
        trainer.development_partitions(rows, ["a"])


def test_content_audit_requires_complete_matching_byte_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    manifest = tmp_path / "samples.csv"
    manifest.write_text("frozen source")
    path = tmp_path / "audit.json"
    entry = {"manifest": "samples.csv", "manifest_sha256": sha256_file(manifest), "manifest_truncated": False,
             "grouping": {"rows": 2}, "bytes": {"checked": 2, "bytes_read": 32, "missing_selected": 0,
                 "archive_members_not_opened": 0, "deferred_by_budget": 0, "hash_mismatches": 0, "sampled_sha256_cross_split_duplicates": 0}}
    path.write_text(json.dumps({"manifests": [entry]}))
    assert trainer.verify_content_audit(path, manifest, sha256_file(manifest))["files_checked"] == 2
    entry["bytes"]["checked"] = 1
    path.write_text(json.dumps({"manifests": [entry]}))
    with pytest.raises(ValueError, match="SOURCE_BYTE_COVERAGE"):
        trainer.verify_content_audit(path, manifest, sha256_file(manifest))


def test_classifier_can_be_built_without_pretrained_downloads(monkeypatch):
    calls = []

    class Tiny(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.fc = torch.nn.Linear(3, 2)

    def construct(*, weights):
        calls.append(weights)
        return Tiny()

    monkeypatch.setitem(classify.ARCHITECTURES, "resnet18", (construct, "DOWNLOAD_MUST_NOT_BE_REQUESTED"))
    model = classify.build("resnet18", 3, pretrained=False)
    assert calls == [None]
    assert model.fc.out_features == 3


def test_normal_development_entry_preserves_sources_and_never_opens_test_images(tmp_path, monkeypatch):
    class Tiny(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.fc = torch.nn.Linear(3, 3)

        def forward(self, images):
            return self.fc(images.mean(dim=(2, 3)))

    rows = []
    classes = ["red", "green", "blue"]
    for split, repeats in (("train", 2), ("val", 1)):
        for label, color in zip(classes, [(255, 0, 0), (0, 255, 0), (0, 0, 255)]):
            for index in range(repeats):
                name = f"{split}-{label}-{index}.png"
                path = tmp_path / name
                Image.new("RGB", (16, 16), color).save(path)
                rows.append({"entry": name, "path": str(path), "split": split, "group_id": name, "label": label})
    rows.append({"entry": "test", "path": str(tmp_path / "TEST_MUST_NOT_OPEN.png"), "split": "test", "group_id": "test", "label": "HELD_OUT_ONLY_LABEL"})
    manifest = tmp_path / "samples.csv"
    with manifest.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    checkpoint = tmp_path / "source.pt"
    torch.save({"arch": "resnet18", "state_dict": Tiny().state_dict(), "classes": classes, "image_size": 16,
                "normalization": {"mean": classify.MEAN, "std": classify.STD}, "temperature": 1.0, "dataset_version": "fixture-v1"}, checkpoint)
    original_sha = sha256_file(checkpoint)
    source = {"model_id": "fixture", "task": "image_classification", "supported_classes": classes,
              "artifact_bundle": {"checkpoint_path": str(checkpoint), "checkpoint_sha256": original_sha,
                                  "split_manifest_path": str(manifest), "dataset_version": "fixture-v1",
                                  "preprocessing_version": "rgb-resize114-centercrop-imagenetnorm-v1"}}
    (tmp_path / "model_registry").mkdir()
    (tmp_path / "model_registry/models.json").write_text(json.dumps({"models": [source]}))
    monkeypatch.setattr(trainer, "ROOT", tmp_path)
    monkeypatch.setattr(trainer, "_resolve_artifact_path", Path)
    monkeypatch.setattr(trainer.model_inference, "_load_registry", lambda: {"models": [source]})
    monkeypatch.setattr(trainer.model_inference, "research_gate", lambda _: {"allowed": True})
    monkeypatch.setattr(trainer.model_inference, "_report", lambda _: {"dataset_id": "synthetic-software-fixture"})
    monkeypatch.setattr(trainer, "enforce_training_license", lambda _: {"status": "SYNTHETIC_TEST_ONLY"})
    monkeypatch.setattr(trainer, "require_training_authorization", lambda *args: None)
    monkeypatch.setattr(trainer, "environment", lambda: {"device": "cpu"})
    monkeypatch.setattr(classify, "build", lambda *args, **kwargs: Tiny())
    monkeypatch.setattr(trainer, "REGULARIZATION", (0.1,))
    result = trainer.run("fixture", tmp_path / "candidate", batch_size=2, threads=1, rounds=100)
    assert result["test_images_opened"] == 0
    assert result["portable_parity"]["argmax_disagreements"] == 0
    assert result["source_artifacts_unchanged"] and result["registry_unchanged"]
    assert sha256_file(checkpoint) == original_sha
    assert set(result["class_support"]) == {"train", "val"}
