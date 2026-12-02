"""CPU thread budget for PyTorch model inference.

PyTorch's intra-op pool defaults to one thread per core, and every parallel operator waits for its slowest thread. On a
shared CPU this multiplies inference time. Measured 2026-11-16 with scripts/bench_head_ct_series.py (36-slice head CT
series, two network passes per slice, Intel Core Ultra 7 255H, 16 cores, while a CPU training run used every core):

    threads                          16      8      4      2      1
    training run only               6.6 s  5.5 s  5.1 s  4.7 s  4.2 s
    plus 12 busy-loop processes    160 s   73 s   63 s   51 s   6.3 s

Inference therefore uses one intra-op thread unless MEDTWIN_TORCH_THREADS sets a positive count (a dedicated host may
measure a better value) or 0 (PyTorch's default). Throughput scales with worker processes instead.

The setting is applied in the thread that runs the network: with OpenMP each thread keeps its own count once it has
run a parallel region, so a value set once at start-up would not reach an API threadpool thread created earlier."""

from __future__ import annotations

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)
DEFAULT_THREADS = 1


def configured_threads() -> Optional[int]:
    """The configured intra-op thread count, or None for PyTorch's default."""
    raw = os.getenv("MEDTWIN_TORCH_THREADS", "").strip()
    if not raw:
        return DEFAULT_THREADS
    try:
        value = int(raw)
    except ValueError:
        logger.warning("MEDTWIN_TORCH_THREADS=%r is not an integer; using %d", raw, DEFAULT_THREADS)
        return DEFAULT_THREADS
    if value < 0:
        logger.warning("MEDTWIN_TORCH_THREADS=%d is negative; using %d", value, DEFAULT_THREADS)
        return DEFAULT_THREADS
    return value or None


def apply() -> int:
    """Set the configured count for the calling thread; returns the count in effect."""
    import torch

    wanted = configured_threads()
    if wanted is not None and torch.get_num_threads() != wanted:
        torch.set_num_threads(wanted)
    return torch.get_num_threads()


def describe() -> dict:
    """The setting, for readiness and worker logs (no model is loaded)."""
    wanted = configured_threads()
    return {"intra_op_threads": wanted if wanted is not None else "PYTORCH_DEFAULT",
            "source": "MEDTWIN_TORCH_THREADS" if os.getenv("MEDTWIN_TORCH_THREADS", "").strip() else "default"}
