"""Per-epoch CUDA memory records (ml_training/cuda_memory.py); no GPU needed."""
import torch

from ml_training import cuda_memory


def test_cpu_training_records_nothing():
    assert cuda_memory.epoch_memory(torch.device("cpu")) == {}


def test_cuda_training_records_peaks_in_mib_and_resets_them(monkeypatch):
    calls = []
    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda device=None: 1536 * 2**20)
    monkeypatch.setattr(torch.cuda, "max_memory_reserved", lambda device=None: 2048 * 2**20 + 2**19)
    monkeypatch.setattr(torch.cuda, "reset_peak_memory_stats", lambda device=None: calls.append(device))
    device = torch.device("cuda")
    assert cuda_memory.epoch_memory(device) == {"cuda_peak_allocated_mib": 1536.0, "cuda_peak_reserved_mib": 2048.5}
    assert calls == [device]
