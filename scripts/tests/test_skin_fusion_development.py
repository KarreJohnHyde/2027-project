"""PAD-UFES V9 fusion trainer: model shapes, loss, weights, test exclusion and the protocol gate (11 December 2026)."""
import json

import numpy as np
import pytest
import torch

from ml_training import skin_fusion_development as fusion


@pytest.mark.parametrize("arch", sorted(fusion.CANDIDATES))
def test_both_candidates_produce_class_logits_and_gradients(arch):
    model = fusion.FusionClassifier(arch, 9, 6, fusion=fusion.CANDIDATES[arch][1], pretrained=False)
    images, clinical = torch.randn(2, 3, 64, 64), torch.randn(2, 9)
    logits = model(images, clinical)
    assert logits.shape == (2, 6)
    fusion.focal_loss(logits, torch.tensor([0, 5]), torch.ones(6)).backward()
    assert model.tabular[0].weight.grad is not None and torch.isfinite(model.tabular[0].weight.grad).all()


def test_clinical_input_changes_the_prediction():
    model = fusion.FusionClassifier("convnext_tiny", 9, 6, fusion="cross_attn", pretrained=False).eval()
    image = torch.randn(1, 3, 64, 64)
    with torch.no_grad():
        assert not torch.allclose(model(image, torch.zeros(1, 9)), model(image, torch.ones(1, 9)))


def test_focal_loss_is_finite_when_saturated_and_respects_class_weights():
    logits = torch.tensor([[60.0, -60.0], [-60.0, 60.0]])
    assert torch.isfinite(fusion.focal_loss(logits, torch.tensor([1, 0]), torch.ones(2)))
    wrong = torch.tensor([[2.0, 0.0], [2.0, 0.0]])
    light = fusion.focal_loss(wrong, torch.tensor([0, 1]), torch.tensor([1.0, 1.0]))
    heavy = fusion.focal_loss(wrong, torch.tensor([0, 1]), torch.tensor([1.0, 5.0]))
    assert heavy > light


def test_class_weights_are_inverse_frequency_and_need_every_class():
    weights = fusion.class_weights(np.array([0, 0, 0, 1]), 2)
    assert weights[1] == pytest.approx(3 * weights[0])
    with pytest.raises(ValueError, match="EVERY_CLASS"):
        fusion.class_weights(np.array([0, 0]), 2)


def test_test_rows_never_reach_development():
    rows = [{"split": "train"}, {"split": "val"}, {"split": "test"}]
    assert [row["split"] for row in fusion.development_rows(rows)] == ["train", "val"]


def test_training_requires_an_approved_protocol(tmp_path):
    protocol = json.loads((fusion.ROOT / "docs/validation/protocols/pad-ufes-multimodal-v9.json").read_text(encoding="utf-8"))
    protocol.update(state="PROPOSED_AWAITING_OWNER_APPROVAL", runs_approved=False)
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps(protocol), encoding="utf-8")
    with pytest.raises(PermissionError, match="PROTOCOL_RUNS_NOT_APPROVED"):
        fusion.main(["--development-only", "--output", str(tmp_path / "run"), "--arch", "convnext_tiny",
                     "--training-protocol", str(path)])
    with pytest.raises(ValueError, match="PROTOCOL_INPUT_SIZE_MISMATCH"):
        fusion.main(["--development-only", "--output", str(tmp_path / "run"), "--arch", "convnext_tiny",
                     "--training-protocol", str(path), "--image-size", "256", "--prepare-only"])
