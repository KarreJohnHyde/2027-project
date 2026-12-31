"""Generated software controls for the V9 2D segmentation arms (HC18); never medical performance evidence."""
import pytest
import torch

from ml_training import pretrained_unet, v9_segmentation


def test_resnet34_unet_builds_without_weights_and_keeps_the_decoder_shape():
    model = pretrained_unet.ResNetUNet(1, 2, pretrained=False, encoder="resnet34").eval()
    assert model.encoder_name == "resnet34" and len(model.layer3) == 6
    with torch.no_grad():
        assert model(torch.zeros(1, 1, 64, 64)).shape == (1, 2, 64, 64)


def test_resnet_unet_default_stays_resnet18_and_refuses_unknown_encoders():
    assert pretrained_unet.ResNetUNet(1, 2, pretrained=False).encoder_name == "resnet18"
    with pytest.raises(ValueError, match="UNSUPPORTED_RESNET_ENCODER"):
        pretrained_unet.ResNetUNet(1, 2, pretrained=False, encoder="resnet50")


def test_resnet34_weights_name_the_approved_file():
    assert pretrained_unet.ENCODER_FILES["resnet34"] == "resnet34-b627a593.pth"


@pytest.mark.parametrize("channels", [1, 3])
def test_convnext_tiny_unetpp_outputs_full_resolution_logits(channels):
    model = v9_segmentation.ConvNeXtUNetPP(channels, 2, pretrained=False).eval()
    with torch.no_grad():
        assert model(torch.zeros(2, channels, 64, 96)).shape == (2, 2, 64, 96)


def test_boundary_loss_rewards_the_true_region_and_handles_empty_masks():
    mask = torch.zeros(1, 1, 32, 32, dtype=torch.long); mask[..., 8:24, 8:24] = 1
    good = torch.full((1, 2, 32, 32), -5.0); good[:, 1][mask[:, 0] == 1] = 5.0; good[:, 0][mask[:, 0] == 0] = 5.0
    bad = good.flip(1)
    assert v9_segmentation.boundary_loss(good, mask) < v9_segmentation.boundary_loss(bad, mask)
    empty = torch.zeros(1, 1, 32, 32, dtype=torch.long)
    assert torch.isfinite(v9_segmentation.boundary_loss(good, empty))


def test_oversampling_weights_rows_below_the_threshold():
    rows = [{"head_circumference_mm": "80"}, {"head_circumference_mm": "150"}, {"head_circumference_mm": "99.9"}]
    assert v9_segmentation.oversample_weights(rows, "head_circumference_mm", 100.0, 4.0) == [4.0, 1.0, 4.0]
    with pytest.raises(ValueError, match="OVERSAMPLE_COLUMN_MISSING"):
        v9_segmentation.oversample_weights([{}], "head_circumference_mm", 100.0, 4.0)
