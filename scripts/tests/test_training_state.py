"""Full training-state persistence: exact continuation on CPU, and every refusal (synthetic tensors only)."""
import os

import pytest
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset, WeightedRandomSampler

from ml_training import training_state as ts

IDENTITY = {"dataset_sha256": "d" * 64, "split_manifest_sha256": "s" * 64, "trainer_sha256": "t" * 64,
            "protocol_sha256": "p" * 64, "config": {"lr": 0.01}}
EPOCHS, STOP = 5, 2


def build():
    torch.manual_seed(7)
    data = torch.Generator().manual_seed(1)
    x, y = torch.randn(64, 6, generator=data), torch.randint(0, 3, (64,), generator=data)
    generators = {"loader": torch.Generator().manual_seed(11), "sampler": torch.Generator().manual_seed(12),
                  "augment": torch.Generator().manual_seed(13)}
    sampler = WeightedRandomSampler(torch.linspace(1, 3, 64), num_samples=64, replacement=True, generator=generators["sampler"])
    shuffled = DataLoader(TensorDataset(x, y), batch_size=16, shuffle=True, generator=generators["loader"])
    weighted = DataLoader(TensorDataset(x, y), batch_size=16, sampler=sampler)
    model = nn.Sequential(nn.Linear(6, 24), nn.ReLU(), nn.Dropout(0.25), nn.Linear(24, 3))
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-2)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=1e-2, total_steps=EPOCHS * 8)
    scaler = torch.amp.GradScaler("cpu")
    return model, optimizer, scheduler, scaler, generators, (shuffled, weighted)


def one_epoch(model, optimizer, scheduler, scaler, generators, loaders):
    steps = 0
    for loader in loaders:
        for inputs, targets in loader:
            inputs = inputs + 0.05 * torch.randn(inputs.shape, generator=generators["augment"])  # augmentation draws
            loss = nn.functional.cross_entropy(model(inputs), targets)
            optimizer.zero_grad()
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            steps += 1
    return steps


def weights(model):
    return torch.cat([v.flatten().float() for v in model.state_dict().values()])


def test_a_full_state_resume_continues_bit_for_bit_including_sampler_augmentation_and_scaler(tmp_path):
    model, optimizer, scheduler, scaler, generators, loaders = build()
    for _ in range(EPOCHS):
        one_epoch(model, optimizer, scheduler, scaler, generators, loaders)
    reference = weights(model)

    model, optimizer, scheduler, scaler, generators, loaders = build()
    step = 0
    for _ in range(STOP):
        step += one_epoch(model, optimizer, scheduler, scaler, generators, loaders)
    ts.save(tmp_path / "state.pt", ts.capture(identity=IDENTITY, model=model, optimizer=optimizer, epoch=STOP, global_step=step,
                                             scheduler=scheduler, scaler=scaler, generators=generators,
                                             budget={"cpu_seconds_used": 12.5}))
    torch.manual_seed(999)  # the interruption
    model, optimizer, scheduler, scaler, generators, loaders = build()
    restored = ts.restore(ts.load(tmp_path / "state.pt", IDENTITY), model=model, optimizer=optimizer, scheduler=scheduler,
                          scaler=scaler, generators=generators)
    assert restored == {"epoch": STOP, "global_step": step, "budget": {"cpu_seconds_used": 12.5}}
    for _ in range(STOP, EPOCHS):
        one_epoch(model, optimizer, scheduler, scaler, generators, loaders)
    assert torch.equal(weights(model), reference)


def test_restoring_the_loader_generator_restores_the_worker_base_seed():
    """A DataLoader draws its workers' base seed from its generator when an epoch's iterator is created."""
    *_, generators, (shuffled, _) = build()
    saved = generators["loader"].get_state()
    first = iter(shuffled)._base_seed  # private attribute, read only to check the mechanism
    generators["loader"].set_state(saved)
    assert iter(shuffled)._base_seed == first


def test_every_mismatch_is_refused(tmp_path):
    model, optimizer, scheduler, scaler, generators, _ = build()
    with pytest.raises(ValueError, match="IDENTITY_INCOMPLETE"):
        ts.capture(identity={"config": {}}, model=model, optimizer=optimizer, epoch=0, global_step=0)
    state = ts.capture(identity=IDENTITY, model=model, optimizer=optimizer, epoch=1, global_step=8, scheduler=scheduler,
                       scaler=scaler, generators=generators)
    path = tmp_path / "state.pt"
    ts.save(path, state)
    with pytest.raises(ValueError, match="FOR_ANOTHER_RUN: trainer_sha256"):
        ts.load(path, {**IDENTITY, "trainer_sha256": "x" * 64})
    with pytest.raises(ValueError, match="COMPONENTS_DIFFER"):
        ts.restore(state, model=model, optimizer=optimizer, scheduler=None, scaler=scaler, generators=generators)
    with pytest.raises(ValueError, match="GENERATORS_DIFFER"):
        ts.restore(state, model=model, optimizer=optimizer, scheduler=scheduler, scaler=scaler, generators={"loader": generators["loader"]})
    data = bytearray(path.read_bytes())
    data[-40] ^= 0xFF
    path.write_bytes(bytes(data))
    with pytest.raises(Exception, match="CHECKPOINT_HASH_MISMATCH"):
        ts.load(path, IDENTITY)


@pytest.mark.skipif(torch.cuda.is_available() and os.environ.get("CUDA_VISIBLE_DEVICES") != "-1", reason="needs a CPU-only process")
def test_cuda_rng_state_cannot_be_restored_without_the_same_devices():
    state = ts.rng_states()
    state["cuda"] = [torch.zeros(16, dtype=torch.uint8)]
    with pytest.raises(RuntimeError, match="CUDA_RNG_DEVICES_DIFFER"):
        ts.restore_rng_states(state)
