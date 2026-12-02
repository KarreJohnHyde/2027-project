"""Per-epoch CUDA memory of the training process (added 2026-11-21 for the malaria out-of-memory investigation).

Under Windows' display driver model nvidia-smi does not report per-process GPU memory (the guard saw a constant
1,836 MiB), so the trainer records PyTorch's own counters: the peak memory its tensors held and the peak its caching
allocator reserved since the previous epoch. Memory outside the allocator (cuDNN workspaces, the CUDA context, other
applications) is not included; the guard's whole-card telemetry stays the reference for that.
"""
from __future__ import annotations


def epoch_memory(device) -> dict:
    """Peak allocated and reserved MiB since the last call on a CUDA device, then reset; {} on any other device."""
    import torch

    if getattr(device, "type", str(device)) != "cuda" or not torch.cuda.is_available():
        return {}
    stats = {"cuda_peak_allocated_mib": round(torch.cuda.max_memory_allocated(device) / 2**20, 1),
             "cuda_peak_reserved_mib": round(torch.cuda.max_memory_reserved(device) / 2**20, 1)}
    torch.cuda.reset_peak_memory_stats(device)
    return stats
