"""Uninterrupted versus resumed training on a deterministic synthetic task (CPU, no medical data).

    python scripts/resume_equivalence_experiment.py [--out result.json]

One small network with dropout, AdamW and a OneCycle schedule is trained on fixed synthetic tensors with a shuffling
DataLoader. It is interrupted after epoch K, written with ``common.save_resume`` (the durable path), loaded with
``common.load_resume(verify_manifest=True)`` into fresh objects, and continued. Variants differ only in what the resume
restores:

- ``full``: model, optimizer, scheduler, epoch, Python/NumPy/torch RNG and the DataLoader generator state;
- ``no_loader_generator``: as full, but the DataLoader generator restarts from its seed (what ml_training/segment.py does:
  its loader generator is seeded at construction and not saved, so data order after a resume differs);
- ``no_rng``: as full, but the global RNG states (dropout draws) are not restored;
- ``weights_only``: model weights only (optimizer moments, schedule position and all RNG lost).

Each variant's final weights are compared with the uninterrupted run: bitwise equality and the maximum absolute
difference. These are CPU results for this synthetic task; GPU kernels without deterministic implementations can
differ even between two uninterrupted runs (see scripts/gpu_power_state_numerics.py), and nothing here makes a
historical run bit-reproducible after the fact.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml_training.common import load_resume, save_resume, set_seed  # noqa: E402
from ml_training.training_resume import restore_rng, rng_state  # noqa: E402

EPOCHS, INTERRUPT_AFTER, SEED = 6, 3, 20261127
IDENTITY = {"experiment": "resume-equivalence", "seed": SEED}


def build():
    set_seed(SEED)
    data = torch.Generator().manual_seed(1)
    x, y = torch.randn(96, 8, generator=data), torch.randint(0, 3, (96,), generator=data)
    loader_generator = torch.Generator().manual_seed(SEED)
    loader = DataLoader(TensorDataset(x, y), batch_size=16, shuffle=True, generator=loader_generator, num_workers=0)
    model = nn.Sequential(nn.Linear(8, 32), nn.ReLU(), nn.Dropout(0.3), nn.Linear(32, 3))
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-2)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=1e-2, total_steps=EPOCHS * len(loader))
    return model, optimizer, scheduler, loader, loader_generator


def epoch(model, optimizer, scheduler, loader):
    model.train()
    for inputs, targets in loader:
        loss = nn.functional.cross_entropy(model(inputs), targets)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        scheduler.step()


def flat(model) -> torch.Tensor:
    return torch.cat([p.detach().flatten() for p in model.state_dict().values()])


def uninterrupted() -> torch.Tensor:
    model, optimizer, scheduler, loader, _ = build()
    for _ in range(EPOCHS):
        epoch(model, optimizer, scheduler, loader)
    return flat(model)


def resumed(variant: str, directory: Path) -> torch.Tensor:
    path = directory / f"{variant}.pt"
    model, optimizer, scheduler, loader, generator = build()
    for _ in range(INTERRUPT_AFTER):
        epoch(model, optimizer, scheduler, loader)
    save_resume(path, IDENTITY, {"epoch": INTERRUPT_AFTER, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                                 "scheduler": scheduler.state_dict(), "rng": rng_state(), "loader_generator": generator.get_state()})
    del model, optimizer, scheduler, loader, generator
    torch.manual_seed(999)  # the interruption: whatever the process did afterwards, the RNG is not where it was
    model, optimizer, scheduler, loader, generator = build()  # a fresh process rebuilds everything from its seed
    state = load_resume(path, IDENTITY, verify_manifest=True)
    if state is None:
        raise RuntimeError(f"RESUME_STATE_MISSING: {path}")
    model.load_state_dict(state["model"])
    if variant != "weights_only":
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
    else:
        import warnings

        with warnings.catch_warnings():  # stepping the schedule without the optimizer is the point of this variant
            warnings.simplefilter("ignore", UserWarning)
            for _ in range(INTERRUPT_AFTER * len(loader)):  # keep the schedule position comparable; moments are lost
                scheduler.step()
    if variant in ("full", "no_loader_generator"):
        restore_rng(state["rng"])
    if variant in ("full", "no_rng"):
        generator.set_state(state["loader_generator"])
    for _ in range(INTERRUPT_AFTER, EPOCHS):
        epoch(model, optimizer, scheduler, loader)
    return flat(model)


def run() -> dict:
    reference = uninterrupted()
    repeat = uninterrupted()
    results = {"uninterrupted_repeat": {"bitwise_identical": bool(torch.equal(reference, repeat)),
                                        "max_abs_difference": float((reference - repeat).abs().max())}}
    with tempfile.TemporaryDirectory() as directory:
        for variant in ("full", "no_loader_generator", "no_rng", "weights_only"):
            weights = resumed(variant, Path(directory))
            results[variant] = {"bitwise_identical": bool(torch.equal(reference, weights)),
                                "max_abs_difference": float((reference - weights).abs().max())}
    return {"epochs": EPOCHS, "interrupted_after": INTERRUPT_AFTER, "device": "cpu", "torch": torch.__version__,
            "results": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = run()
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
