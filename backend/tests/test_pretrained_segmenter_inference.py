import hashlib

import pytest
import torch
from PIL import Image

from app.services import model_inference
from ml_training.pretrained_unet import ARCH_NAME, ResNetUNet
from ml_training.segment import SegmentationSet


def save_checkpoint(path, payload):
    torch.save(payload, path)
    return {
        "model_id": "synthetic_polyp_segmenter",
        "evaluation_device": "cpu",
        "artifact_bundle": {
            "checkpoint_path": str(path),
            "checkpoint_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        },
    }


@pytest.mark.parametrize("in_channels", [1, 3])
def test_pretrained_segmenter_serving_matches_training_logits(tmp_path, in_channels):
    input_size = 64
    with torch.random.fork_rng(devices=[]):
        torch.random.default_generator.manual_seed(20261120)
        training_model = ResNetUNet(in_channels, 2, pretrained=False).eval()
        pixels = torch.randint(256, (71, 83, 3), dtype=torch.uint8).numpy()

    image_path = tmp_path / "image.png"
    mask_path = tmp_path / "mask.png"
    image = Image.fromarray(pixels)
    image.save(image_path)
    Image.new("L", image.size).save(mask_path)
    rgb = in_channels == 3
    dataset = SegmentationSet([{"path": image_path, "mask_path": mask_path}], input_size, train=False, rgb=rgb)
    training_tensor, _ = dataset[0]

    model = save_checkpoint(tmp_path / "model.pt", {
        "kind": "semantic_segmenter",
        "arch": ARCH_NAME,
        "arch_params": {"spatial_dims": 2, "in_channels": in_channels, "out_channels": 2,
                        "encoder": "resnet18", "encoder_source": training_model.encoder_source},
        "state_dict": training_model.state_dict(),
        "classes": ["polyp"],
        "input_size": input_size,
        "color": "rgb" if rgb else "gray",
        "foreground_label": "polyp",
    })
    network, payload, device = model_inference.load_model(model)
    assert device.type == "cpu"
    with torch.inference_mode():
        expected = training_model(training_tensor[None])

    served_logits = []

    def capture_logits(_network, _inputs, output):
        served_logits.append(output)

    with network.register_forward_hook(capture_logits):
        result = model_inference.run_model(model, image_path)

    assert result["type"] == "segmentation"
    assert result["image_size"] == list(image.size)
    [actual] = served_logits
    torch.testing.assert_close(actual, expected, rtol=0, atol=0)

    # The upload path computes applicability features before running segmentation.
    _, *encoder_features = model_inference.image_features(network, payload, device, image)
    assert [stage.shape for stage in encoder_features] == [(64,), (64,), (128,), (256,), (512,)]


def test_unknown_segmenter_architecture_is_refused(tmp_path):
    model = save_checkpoint(tmp_path / "unknown.pt", {
        "kind": "semantic_segmenter",
        "arch": "example.UnknownSegmenter",
        "state_dict": {},
    })
    with pytest.raises(model_inference.InferenceNotPermitted, match="^UNSUPPORTED_SEMANTIC_SEGMENTER_ARCH$"):
        model_inference.load_model(model)
