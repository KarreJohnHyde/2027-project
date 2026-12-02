"""Known numerical controls; malformed networks must refuse, not invent outputs."""
import numpy as np
from PIL import Image
import pytest
import torch

from app.services import model_inference as inference


class Frozen(torch.nn.Module):
    def __init__(self, value):
        super().__init__(); self.value = value
    def forward(self, value):
        assert torch.is_inference_mode_enabled()
        return self.value


def test_classifier_parity_and_nonfinite_or_shape_refusal(monkeypatch):
    monkeypatch.setattr(inference, "classifier_tensor", lambda *args: torch.zeros(1,3,4,4))
    payload = {"classes": ["fixture-a", "fixture-b"], "temperature": 1.0}
    image = Image.new("RGB", (20, 10))
    result = inference.classify(Frozen(torch.tensor([[.1, .5]])), payload, torch.device("cpu"), image)
    expected = torch.softmax(torch.tensor([.1,.5]), 0).numpy()
    by_name = {r["class"]: r["probability"] for r in result["classes"]}
    np.testing.assert_allclose([by_name[name] for name in payload["classes"]], expected, rtol=1e-6)
    for output in [torch.zeros(1,3), torch.tensor([[float("nan"), 0.0]])]:
        with pytest.raises(inference.InferenceNotPermitted): inference.classify(Frozen(output), payload, torch.device("cpu"), image)
    with pytest.raises(inference.InferenceNotPermitted): inference.classify(Frozen(torch.zeros(1,2)), {**payload, "temperature": 0}, torch.device("cpu"), image)


def test_multilabel_extreme_logits_are_finite_without_overflow(monkeypatch):
    monkeypatch.setattr(inference, "multilabel_tensor", lambda *args: torch.zeros(1,3,4,4))
    payload = {"classes": ["a","b","c"], "label_keys": ["a","b","c"], "thresholds": {"a": .5,"b": .5,"c": .5}}
    with np.errstate(over="raise", invalid="raise"):
        result = inference.classify_multilabel(Frozen(torch.tensor([[-1000.,1000.,0.]])), payload, torch.device("cpu"), Image.new("RGB", (20,10)))
    assert [r["probability"] for r in result["labels"]] == [0,1,.5]


def test_detector_clips_all_coordinates_and_refuses_nan_or_mismatched_arrays():
    image = Image.new("RGB", (20,10)); payload = {"classes": ["fixture"], "score_threshold": .5}
    good = [{"boxes": torch.tensor([[-5.,-3.,25.,12.],[25.,1.,30.,2.]]), "scores": torch.tensor([.8,.7])}]
    result = inference.detect(Frozen(good), payload, torch.device("cpu"), image)
    assert result["boxes"][0]["bbox_xyxy"] == [0,0,20,10] and len(result["boxes"]) == 1
    assert result["degenerate_boxes_omitted"] == 1
    for value in [{"boxes": torch.zeros(2,4), "scores": torch.zeros(1)}, {"boxes": torch.zeros(1,4), "scores": torch.tensor([float("nan")])}]:
        with pytest.raises(inference.InferenceNotPermitted): inference.detect(Frozen([value]), payload, torch.device("cpu"), image)


def test_segmentation_restores_native_pixels_and_refuses_wrong_channels(monkeypatch):
    monkeypatch.setattr(inference, "segmenter_tensor", lambda *args: torch.zeros(1,3,8,8))
    image = Image.new("RGB", (20,10)); payload = {"classes": ["fixture"]}
    logits = torch.zeros(1,2,8,8); logits[:,1] = 5
    result = inference.segment(Frozen(logits), payload, torch.device("cpu"), image)
    assert result["image_size"] == [20,10] and result["segments"][0]["area_px"] == 200
    with pytest.raises(inference.InferenceNotPermitted): inference.segment(Frozen(torch.zeros(1,1,8,8)), payload, torch.device("cpu"), image)


def test_single_class_segmentation_does_not_inherit_legacy_vessel_label(monkeypatch):
    monkeypatch.setattr(inference, "segmenter_tensor", lambda *args: torch.zeros(1,1,8,8))
    payload = {"classes": ["fetal_head"], "foreground_label": "vessel"}
    logits = torch.zeros(1,2,8,8); logits[:,1] = 5
    result = inference.segment(Frozen(logits), payload, torch.device("cpu"), Image.new("L", (20,10)))
    assert result["foreground_label"] == "fetal_head" and result["foreground_classes"] == ["fetal_head"]
    assert result["foreground_area_px"] == result["vessel_area_px"] == 200
    assert payload["foreground_label"] == "vessel"
    assert inference.segmentation_foreground_label({"classes": ["left", "right"], "foreground_label": "vessel"}) == "vessel"
    assert inference.segmentation_foreground_label({"classes": ["left", "right"]}) == "foreground"


def test_volume_validation_preserves_training_helper_contract_and_serving_channel_checks():
    from app.services.volume_inference import _validate_logits, VolumeInputError
    logits = torch.zeros(1,2,4,4,4)
    _validate_logits(logits, {})
    with pytest.raises(VolumeInputError): _validate_logits(logits, {"architecture": {"out_channels": 3}})
    logits[0,0,0,0,0] = float("nan")
    with pytest.raises(VolumeInputError): _validate_logits(logits, {})
