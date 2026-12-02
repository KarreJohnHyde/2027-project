"""ImageNet initialisation from the local cache only, and the protocol gate for a once-only classifier test."""
import json

import pytest
import torch

from ml_training import classification_development as development

BASE = ["--task-id", "t", "--model-id", "m", "--display-name", "d", "--modality", "MICROSCOPY", "--anatomy", "blood",
        "--development-only"]


def test_final_test_needs_a_protocol_and_uncapped_data(tmp_path):
    with pytest.raises(SystemExit):
        development.main([*BASE, "--output", str(tmp_path / "a"), "--final-test"])
    protocol = tmp_path / "protocol.json"
    protocol.write_text(json.dumps({"status": "DECLARED_BEFORE_RUN", "model_id": "m", "task_id": "t", "primary_metric": "accuracy"}), encoding="utf-8")
    with pytest.raises(SystemExit):
        development.main([*BASE, "--output", str(tmp_path / "b"), "--final-test", "--protocol", str(protocol), "--max-train-samples", "10"])


def test_protocol_must_name_this_model_and_task(tmp_path):
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps({"status": "DECLARED_BEFORE_RUN", "model_id": "other", "task_id": "t", "primary_metric": "accuracy"}), encoding="utf-8")
    with pytest.raises(ValueError, match="PROTOCOL_DECLARED_FOR_THIS_MODEL_AND_TASK_REQUIRED"):
        development.bound_protocol(path, "m", "t")


def test_imagenet_weights_are_never_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(torch.hub, "get_dir", lambda: str(tmp_path))
    with pytest.raises(FileNotFoundError, match="IMAGENET_WEIGHTS_NOT_IN_LOCAL_CACHE:resnet18"):
        development.cached_imagenet_weights("resnet18")
    (tmp_path / "checkpoints").mkdir()
    (tmp_path / "checkpoints" / "resnet18-f37072fd.pth").write_bytes(b"synthetic placeholder")
    record = development.cached_imagenet_weights("resnet18")
    assert record["downloads"] is False and len(record["sha256"]) == 64
