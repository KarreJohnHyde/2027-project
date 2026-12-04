"""Serving reproduces the evaluated precision: float32 for a CPU-evaluated checkpoint, CUDA autocast otherwise."""

import pytest

torch = pytest.importorskip("torch")

from app.services.model_inference import evaluated_precision, image_features  # noqa: E402


def test_a_cpu_evaluated_checkpoint_is_served_in_float32_and_described_truthfully():
    context, note = evaluated_precision(torch.device("cpu"), {"evaluation_device": "cpu"})
    assert "float32, as in the held-out evaluation" in note and "differs" not in note
    with context:
        assert (torch.ones(2, 2) @ torch.ones(2, 2)).dtype == torch.float32


def test_a_gpu_evaluated_checkpoint_on_cpu_declares_the_difference():
    _, note = evaluated_precision(torch.device("cpu"), {"evaluation_device": None})
    assert "differs from the evaluated bfloat16 CUDA configuration" in note
    _, legacy = evaluated_precision(torch.device("cpu"))
    assert legacy == note


@pytest.mark.parametrize("evaluation_device,dtype", [(None, torch.bfloat16), ("cpu", torch.float32)])
def test_applicability_features_use_the_precision_their_reference_was_fitted_in(evaluation_device, dtype):
    # References hold bfloat16 features; in float32 the C-NMC gate declined all of 100 validation cells on CPU.
    from PIL import Image
    from torchvision.models import resnet18

    network, seen = resnet18(num_classes=2).eval(), []
    network.layer1[0].conv1.register_forward_hook(lambda module, inputs, output: seen.append(output.dtype))
    payload = {"kind": "image_classifier", "arch": "resnet18", "image_size": 64, "evaluation_device": evaluation_device,
               "normalization": {"mean": [0.5] * 3, "std": [0.5] * 3}}
    image_features(network, payload, torch.device("cpu"), Image.new("RGB", (80, 80), (120, 80, 160)))
    assert seen == [dtype]
