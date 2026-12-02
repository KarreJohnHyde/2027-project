"""Pretrained-encoder U-Net shapes and the protocol gate for a once-only final test (synthetic only)."""
import json

import pytest
import torch

from ml_training import segment
from ml_training.pretrained_unet import ResNetUNet, imagenet_resnet18_path


@pytest.mark.parametrize("channels", [1, 3])
def test_logits_match_the_input_grid(channels):
    model = ResNetUNet(channels, 2, pretrained=False).eval()
    with torch.no_grad():
        out = model(torch.randn(2, channels, 96, 128))
    assert out.shape == (2, 2, 96, 128)


@pytest.mark.skipif(not imagenet_resnet18_path().is_file(), reason="ImageNet ResNet-18 is not in the local torch cache")
def test_pretrained_encoder_comes_from_the_verified_local_cache():
    model = ResNetUNet(3, 2, pretrained=True)
    assert model.encoder_source["sha256"].startswith("f37072fd")


def test_final_test_needs_a_declared_protocol(tmp_path):
    with pytest.raises(SystemExit):
        segment.main(["--development-only", "--output", str(tmp_path / "out"), "--task-id", "t", "--model-id", "m",
                      "--display-name", "d", "--modality", "ENDOSCOPY", "--anatomy", "intestines", "--final-test"])


def test_protocol_must_name_this_model_and_task(tmp_path):
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps({"status": "DECLARED_BEFORE_RUN", "model_id": "other", "task_id": "t", "primary_metric": "dice"}), encoding="utf-8")
    with pytest.raises(ValueError, match="PROTOCOL_DECLARED_FOR_THIS_MODEL_AND_TASK_REQUIRED"):
        segment.bound_protocol(path, "m", "t")
    path.write_text(json.dumps({"status": "DECLARED_BEFORE_RUN", "model_id": "m", "task_id": "t", "primary_metric": "dice"}), encoding="utf-8")
    record, digest = segment.bound_protocol(path, "m", "t")
    assert record["primary_metric"] == "dice" and len(digest) == 64
