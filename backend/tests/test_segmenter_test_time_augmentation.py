"""Flip-averaged segmentation: serving reproduces the trainer's prediction exactly; unknown modes are refused."""
import hashlib

import numpy as np
import pytest
import torch
from PIL import Image

from app.services import model_inference
from ml_training.pretrained_unet import ARCH_NAME, ResNetUNet
from ml_training.segment import SegmentationSet, tta_logits


def checkpoint(tmp_path, network, tta, size=64):
    path = tmp_path / f"model-{tta}.pt"
    torch.save({"kind": "semantic_segmenter", "arch": ARCH_NAME,
                "arch_params": {"spatial_dims": 2, "in_channels": 3, "out_channels": 2, "encoder": "resnet18", "encoder_source": network.encoder_source},
                "state_dict": network.state_dict(), "classes": ["polyp"], "input_size": size, "color": "rgb", "foreground_label": "polyp",
                "test_time_augmentation": tta}, path)
    return {"model_id": "synthetic_tta_segmenter", "evaluation_device": "cpu",
            "artifact_bundle": {"checkpoint_path": str(path), "checkpoint_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}}


def test_served_flip_averaged_mask_equals_the_trainers(tmp_path):
    torch.manual_seed(20261120)
    network = ResNetUNet(3, 2, pretrained=False).eval()
    pixels = np.random.default_rng(1).integers(0, 256, (64, 64, 3), dtype=np.uint8)
    image_path, mask_path = tmp_path / "image.png", tmp_path / "mask.png"
    Image.fromarray(pixels).save(image_path)
    Image.new("L", (64, 64)).save(mask_path)
    tensor, _ = SegmentationSet([{"path": image_path, "mask_path": mask_path}], 64, train=False, rgb=True)[0]
    with torch.inference_mode():
        expected = tta_logits(network, tensor[None], "hflip").argmax(1)[0].numpy()
    served = model_inference.run_model(checkpoint(tmp_path, network, "hflip"), image_path)
    from pycocotools import mask as coco_mask

    served_mask = np.zeros((64, 64), dtype=np.uint8)
    for segment in served["segments"]:
        rle = {"size": segment["rle"]["size"], "counts": segment["rle"]["counts"].encode("ascii")}
        served_mask[coco_mask.decode(rle) > 0] = segment["class_index"]
    # Source and model grids are both 64 x 64 here, so the served mask must equal the trainer's flip-averaged mask exactly.
    assert np.array_equal(served_mask, expected)
    assert served["foreground_area_px"] == int((expected > 0).sum())
    # Averaging is not a no-op for this network: the plain prediction's logits differ from the flip-averaged ones.
    with torch.inference_mode():
        assert not torch.equal(tta_logits(network, tensor[None], "hflip"), tta_logits(network, tensor[None], None))


def test_unknown_augmentation_is_refused(tmp_path):
    torch.manual_seed(1)
    network = ResNetUNet(3, 2, pretrained=False).eval()
    image_path = tmp_path / "image.png"
    Image.fromarray(np.zeros((64, 64, 3), dtype=np.uint8)).save(image_path)
    with pytest.raises(model_inference.InferenceNotPermitted, match="UNSUPPORTED_TEST_TIME_AUGMENTATION"):
        model_inference.run_model(checkpoint(tmp_path, network, "rotate90"), image_path)
