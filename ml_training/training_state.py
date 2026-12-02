"""Full training-state persistence for future trainers (exact continuation after an interruption).

``capture`` gathers everything an exact continuation needs; ``restore`` puts it back into freshly built objects and
refuses a state written for a different run identity. Writing goes through ``ml_training.durable_checkpoint``
(temporary file, fsync, reload check, SHA-256 manifest, previous generation, atomic replace).

Captured: model parameters and buffers; optimizer; scheduler; AMP GradScaler; Python, NumPy, torch CPU and every CUDA
RNG state; the state of each named ``torch.Generator`` (DataLoader shuffle and sampler generators, and any augmentation
generators). Worker seeds need no separate entry: a DataLoader draws its workers' base seed from its generator when an
epoch's iterator is created, so restoring the generator before the next epoch restores the worker seeds. Epoch, global
step, budget state and an identity (dataset, split manifest, trainer source and protocol SHA-256 plus configuration).

Limits: on GPU, kernels without deterministic implementations (for example 2-D cross-entropy) can differ even between
two uninterrupted runs, so exact continuation is a CPU or fully deterministic-kernel property (see
scripts/resume_equivalence_experiment.py and scripts/gpu_power_state_numerics.py). Existing registered trainers are
not changed by this module; it is for trainers written or revised after 27 Nov 2026. Historical runs stay as recorded.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

import numpy as np
import torch

SCHEMA = "medtwin.training-state.v1"
IDENTITY_KEYS = ("dataset_sha256", "split_manifest_sha256", "trainer_sha256", "protocol_sha256", "config")


def rng_states() -> dict:
    state = {"python": random.getstate(), "numpy": np.random.get_state(), "torch": torch.get_rng_state()}
    if torch.cuda.is_available():
        state["cuda"] = torch.cuda.get_rng_state_all()
    return state


def restore_rng_states(state: dict) -> None:
    random.setstate(state["python"])
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch"])
    if "cuda" in state:
        if not torch.cuda.is_available() or torch.cuda.device_count() != len(state["cuda"]):
            raise RuntimeError("TRAINING_STATE_CUDA_RNG_DEVICES_DIFFER: exact continuation is impossible on this machine")
        torch.cuda.set_rng_state_all(state["cuda"])


def capture(*, identity: dict, model, optimizer, epoch: int, global_step: int, scheduler=None, scaler=None,
            generators: Optional[dict[str, torch.Generator]] = None, budget: Optional[dict] = None) -> dict:
    missing = [key for key in IDENTITY_KEYS if key not in identity]
    if missing:
        raise ValueError(f"TRAINING_STATE_IDENTITY_INCOMPLETE: {missing}")
    return {"schema": SCHEMA, "identity": identity, "epoch": epoch, "global_step": global_step,
            "model": model.state_dict(), "optimizer": optimizer.state_dict(),
            "scheduler": scheduler.state_dict() if scheduler is not None else None,
            "scaler": scaler.state_dict() if scaler is not None else None, "rng": rng_states(),
            "generators": {name: g.get_state() for name, g in (generators or {}).items()}, "budget": budget or {}}


def save(path: Path, state: dict) -> dict:
    from ml_training.durable_checkpoint import write_checkpoint

    return write_checkpoint(path, state, required_keys=("schema", "identity", "model", "optimizer", "rng", "epoch"),
                            metadata={"epoch": state["epoch"], "global_step": state["global_step"]})


def load(path: Path, identity: dict) -> dict:
    """Load and verify (bytes against the manifest; identity against this run). Refuses rather than guessing."""
    from ml_training.durable_checkpoint import require_valid, torch_load_trusted

    require_valid(path)
    state = torch_load_trusted(path)
    if not isinstance(state, dict) or state.get("schema") != SCHEMA:
        raise ValueError(f"TRAINING_STATE_SCHEMA_UNKNOWN: {path}")
    different = sorted(key for key in set(identity) | set(state["identity"]) if state["identity"].get(key) != identity.get(key))
    if different:
        raise ValueError(f"TRAINING_STATE_FOR_ANOTHER_RUN: {', '.join(different)}")
    return state


def restore(state: dict, *, model, optimizer, scheduler=None, scaler=None,
            generators: Optional[dict[str, torch.Generator]] = None) -> dict:
    """Restore into freshly built objects. Every component the state holds must have a receiver, and vice versa."""
    if (scheduler is None) != (state["scheduler"] is None) or (scaler is None) != (state["scaler"] is None):
        raise ValueError("TRAINING_STATE_COMPONENTS_DIFFER: scheduler or scaler present on one side only")
    names = set(generators or {})
    if names != set(state["generators"]):
        raise ValueError(f"TRAINING_STATE_GENERATORS_DIFFER: saved {sorted(state['generators'])}, given {sorted(names)}")
    model.load_state_dict(state["model"])
    optimizer.load_state_dict(state["optimizer"])
    if scheduler is not None:
        scheduler.load_state_dict(state["scheduler"])
    if scaler is not None:
        scaler.load_state_dict(state["scaler"])
    for name, generator in (generators or {}).items():
        generator.set_state(state["generators"][name])
    restore_rng_states(state["rng"])
    return {"epoch": state["epoch"], "global_step": state["global_step"], "budget": state["budget"]}
