"""Generated software controls for the V9 fetal-planes classifier arms; never medical performance evidence."""
import pytest
import torch
from PIL import Image

from ml_training import classify


@pytest.mark.parametrize("arch", ["convnext_tiny", "efficientnet_b2"])
def test_v9_architectures_build_with_the_requested_head(arch):
    model = classify.build(arch, 6, pretrained=False).eval()
    with torch.no_grad():
        assert model(torch.zeros(1, 3, 64, 64)).shape == (1, 6)


@pytest.mark.parametrize("arch, file_name", [("convnext_tiny", "convnext_tiny-983f1562.pth"),
                                             ("efficientnet_b2", "efficientnet_b2_rwightman-c35c1473.pth")])
def test_v9_architectures_name_the_approved_weight_files(arch, file_name):
    assert classify.ARCHITECTURES[arch][1].url.endswith("/" + file_name)


def test_autocontrast_normalization_is_applied_in_training_and_evaluation():
    low_contrast = Image.new("L", (40, 40), 100)
    low_contrast.paste(120, (0, 0, 20, 40))
    image = low_contrast.convert("RGB")
    _, plain = classify.transforms_for(32)
    _, normalized = classify.transforms_for(32, intensity="autocontrast")
    spread = lambda tensor: float(tensor.max() - tensor.min())
    assert spread(normalized(image)) > spread(plain(image)) * 2
    train, _ = classify.transforms_for(32, intensity="autocontrast")
    assert any(isinstance(step, classify.Autocontrast) for step in train.transforms)


def test_unknown_intensity_normalization_is_refused():
    with pytest.raises(ValueError, match="UNKNOWN_INTENSITY_NORMALIZATION"):
        classify.transforms_for(32, intensity="histogram")
