"""CPU run receipts must work with a CUDA build and zero visible CUDA devices."""

from ml_training import common
import pytest


@pytest.mark.parametrize("reported_available", [False, True])
def test_cpu_environment_does_not_initialize_cudnn(monkeypatch, reported_available):
    monkeypatch.setattr(common.torch.cuda, "is_available", lambda: reported_available)
    monkeypatch.setattr(common.torch.cuda, "device_count", lambda: 0)

    def unavailable():
        raise AssertionError("A CPU receipt attempted cuDNN initialization")

    monkeypatch.setattr(common.torch.backends.cudnn, "version", unavailable)
    result = common.environment()
    assert common.device().type == "cpu"
    assert result["device"] == "cpu"
    assert result["cudnn"] is None
    assert result["cuda_runtime"] == common.torch.version.cuda
