"""Epoch-level recovery for the trainers that had none (owner instruction 2026-11-21: every training job must recover
from interruption, run detached, log interruptions and clean up safely).

On 2026-11-20 a Windows Update restart stopped every job. The volumetric trainer resumed from its resume.pt, but the
2-D segmenter, the image classifier and the research_2d trainer had to start again from scratch. These helpers give
them the same recovery as `ml_training.common.save_resume`/`load_resume`:

* after every epoch the full training state (model, optimiser, scheduler, epoch, best state, history and random-number
  states) is written atomically to `resume.pt`, tagged with an identity of everything that defines the run;
* a resumed run must present the identical identity (configuration, protocol, split manifest and trainer source), or
  it is refused;
* the protected test split is guarded: `test-started.json` is written immediately before the one permitted test pass,
  and a run interrupted after that point is never resumed automatically, because a second pass would be a second look
  at the test data. That case needs the owner's decision.

A resumed run continues the same optimiser and schedule, but its data order differs from an uninterrupted run, so every
resume is logged where it happened.
"""
from __future__ import annotations

import json
import os
import random
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch

RESUME_FILE = "resume.pt"
TEST_MARKER = "test-started.json"



@contextmanager
def training_run_lock(directory: Path):
    """Hold the single-writer lock through checkpoint and report writes. The OS releases it on exit."""
    target = directory.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = target.with_name(f".{target.name}.training.lock")
    with lock_path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise PermissionError(f"TRAINING_RUN_ALREADY_OWNED: {target}") from exc
        yield

def rng_state() -> dict:
    state = {"python": random.getstate(), "numpy": np.random.get_state(), "torch": torch.get_rng_state()}
    if torch.cuda.is_available():
        state["cuda"] = torch.cuda.get_rng_state_all()
    return state


def restore_rng(state: dict) -> None:
    random.setstate(state["python"])
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch"])
    if "cuda" in state and torch.cuda.is_available():
        torch.cuda.set_rng_state_all(state["cuda"])


def refuse_if_test_started(directory: Path, scope: str = "") -> None:
    marker = directory / (f"{scope}-{TEST_MARKER}" if scope else TEST_MARKER)
    if marker.exists():
        raise SystemExit(f"RESUME_REFUSED_TEST_ALREADY_STARTED: {marker} exists. The protected test split was already opened, "
                         "so this run is not resumed automatically; resuming would be a second test pass and needs the owner's decision.")


def mark_test_started(directory: Path, details: dict, scope: str = "") -> Path:
    """Written once, immediately before the protected test split is opened (refuses if it already exists)."""
    marker = directory / (f"{scope}-{TEST_MARKER}" if scope else TEST_MARKER)
    with marker.open("x", encoding="utf-8") as handle:
        json.dump({"test_started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **details}, handle, indent=2)
    return marker
