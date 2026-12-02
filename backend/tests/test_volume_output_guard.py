"""A volumetric network that returns anything but one logits tensor is refused with VolumeInputError, not an
AttributeError, before any label is read. Tiny randomly initialised networks on synthetic volumes; no checkpoint."""

import numpy as np
import pytest
import torch

from app.services import volume_inference
from app.services.volume_inference import (
    VolumeInput,
    VolumeInputError,
    _validate_logits,
)


class _TwoHeads(torch.nn.Module):
    """A multi-output network: MONAI's sliding window then returns a tuple."""

    def __init__(self):
        super().__init__()
        self.conv = torch.nn.Conv3d(1, 2, 1)

    def forward(self, x):
        y = self.conv(x)
        return y, y


class _OneHead(_TwoHeads):
    def forward(self, x):
        return self.conv(x)


@pytest.mark.parametrize("output", [(torch.zeros(1, 2, 4, 4, 4),), {"logits": torch.zeros(1, 2, 4, 4, 4)}, np.zeros((1, 2, 4, 4, 4)), None])
def test_anything_but_one_tensor_is_refused(output):
    with pytest.raises(VolumeInputError) as refused:
        _validate_logits(output, {})
    assert refused.value.codes == ["MODEL_OUTPUT_INVALID"]


def test_a_valid_tensor_is_returned_unchanged():
    logits = torch.randn(1, 3, 4, 4, 4)
    assert _validate_logits(logits, {"architecture": {"out_channels": 3}}) is logits


def _volume():
    return VolumeInput(np.random.default_rng(0).normal(size=(8, 8, 8)).astype(np.float32), (1.0, 1.0, 1.0), [])


def test_predict_refuses_a_multi_output_network_instead_of_crashing():
    payload = {"patch_size": [8, 8, 8], "architecture": {"out_channels": 2}}
    with pytest.raises(VolumeInputError) as refused:
        volume_inference.predict(_TwoHeads().eval(), payload, torch.device("cpu"), _volume())
    assert refused.value.codes == ["MODEL_OUTPUT_INVALID"]


def test_predict_is_unchanged_for_a_single_output_network():
    torch.manual_seed(0)
    network, volume = _OneHead().eval(), _volume()
    payload = {"patch_size": [8, 8, 8], "architecture": {"out_channels": 2}}
    labels = volume_inference.predict(network, payload, torch.device("cpu"), volume)
    with torch.inference_mode():
        expected = network(torch.from_numpy(volume_inference.normalise(volume.image)[None, None])).argmax(1)[0].numpy().astype(np.uint8)
    assert labels.shape == (8, 8, 8) and np.array_equal(labels, expected)


@pytest.mark.parametrize("version", [None, 3, ["v1"], "not-a-trainer"])
def test_an_unknown_or_malformed_trainer_version_is_refused(version):
    with pytest.raises(VolumeInputError) as refused:
        volume_inference.build_network({"trainer_version": version, "architecture": {}})
    assert refused.value.codes == ["UNSUPPORTED_TRAINER_VERSION"]
