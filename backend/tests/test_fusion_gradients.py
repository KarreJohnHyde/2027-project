"""Synthetic mathematics only; these checks do not validate clinical fusion."""
import pytest
import torch

from app.services.fusion_layer import GatedMultimodalFusionLayer


@pytest.mark.parametrize("shape", [(4,), (3, 4), (2, 3, 4)])
def test_attention_is_differentiable_for_individual_and_batched_embeddings(shape):
    torch.manual_seed(17)
    layer = GatedMultimodalFusionLayer(4, 4, 4, 6, 5)
    inputs = {mod: torch.randn(*shape, requires_grad=True) for mod in ("IMAGE", "ECG")}
    fused, weights = layer(inputs, {"IMAGE": 1, "ECG": 1, "REPORT": 0})
    assert fused.shape == (*shape[:-1], 6)
    assert torch.allclose(sum(weights.values()), torch.ones(shape[:-1]))
    assert torch.count_nonzero(weights["REPORT"]) == 0
    fused.square().sum().backward()
    for parameter in (layer.w_g.weight, layer.w_g.bias, layer.v):
        assert parameter.grad is not None and torch.isfinite(parameter.grad).all()
        assert torch.count_nonzero(parameter.grad) > 0
    for embedding in inputs.values():
        assert embedding.grad is not None and torch.isfinite(embedding.grad).all()


def test_batch_members_have_independent_attention_and_match_individual_evaluation():
    torch.manual_seed(23)
    layer = GatedMultimodalFusionLayer(4, 4, 4, 6, 5)
    inputs = {mod: torch.randn(3, 4) for mod in ("IMAGE", "ECG", "REPORT")}
    mask = dict.fromkeys(inputs, 1)
    batched, weights = layer(inputs, mask)
    for index in range(3):
        single, single_weights = layer({mod: value[index] for mod, value in inputs.items()}, mask)
        assert torch.allclose(batched[index], single, atol=1e-6)
        for mod in inputs:
            assert torch.allclose(weights[mod][index], single_weights[mod], atol=1e-6)


def test_per_sample_lab_mask_ignores_unavailable_values_and_all_missing_rows():
    layer = GatedMultimodalFusionLayer(2, d_common=3, d_in_lab=1)
    image = torch.tensor([[1., 2.], [3., 4.], [float("nan"), 6.]], requires_grad=True)
    lab = torch.tensor([[8.], [float("nan")], [float("nan")]], requires_grad=True)
    fused, weights = layer({"IMAGE": image, "LAB": lab},
                           {"IMAGE": torch.tensor([True, True, False]), "LAB": torch.tensor([True, False, False])})
    assert torch.equal(weights["IMAGE"][1:], torch.tensor([1., 0.]))
    assert torch.count_nonzero(weights["LAB"][1:]) == 0
    assert torch.equal(fused[2], torch.zeros(3))
    assert torch.isfinite(fused).all()
    fused.square().sum().backward()
    assert torch.isfinite(lab.grad).all() and torch.count_nonzero(lab.grad[1:]) == 0
    assert torch.isfinite(image.grad).all() and torch.count_nonzero(image.grad[2]) == 0
