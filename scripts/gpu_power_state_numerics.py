"""Does the laptop's power state change GPU training numerics? A small synthetic probe (no medical data).

    python -m ml_training.gpu_guard --session <dir> -- python scripts/gpu_power_state_numerics.py --out <file.json>

On battery the GPU is power-limited (lower clocks). Clock speed should not change the result of a deterministic kernel,
but that is an assumption until measured. The probe trains a small convolutional network on fixed synthetic tensors
twice in each of two modes and records every loss and the SHA-256 of the final weights:

- ``strict``: ``torch.use_deterministic_algorithms(True)``; any difference between runs or power states is a real
  numerical difference.
- ``trainer``: the settings of ``ml_training.common.set_seed`` (cuDNN deterministic, benchmark off, deterministic
  algorithms NOT enforced), as used by the SYNTAX trainer; run-to-run differences here show nondeterminism that exists
  whatever the power state.

Run it once on battery and once on mains power and compare the JSON files with ``--compare a.json b.json``. A match
in ``strict`` mode shows the power state did not change deterministic arithmetic on this GPU and driver for these
kernels; it does not make a historical run bit-reproducible.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")


def _power() -> dict:
    try:
        import psutil

        battery = psutil.sensors_battery()
        return {"on_mains": None if battery is None else bool(battery.power_plugged),
                "battery_percent": None if battery is None else battery.percent}
    except Exception:  # noqa: BLE001 - power state is descriptive only
        return {"on_mains": None, "battery_percent": None}


def run(mode: str, steps: int = 60) -> dict:
    import torch
    from torch import nn

    torch.manual_seed(20261127)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    torch.use_deterministic_algorithms(mode == "strict")
    device = torch.device("cuda")
    generator = torch.Generator().manual_seed(7)
    images = torch.randn(8, 1, 64, 64, generator=generator).to(device)
    targets = torch.randint(0, 26, (8, 64, 64), generator=generator).to(device)
    # strict: layers with deterministic CUDA kernels only. trainer: adds weighted 2-D cross-entropy and bilinear
    # upsampling, whose CUDA kernels may use atomic adds (run-to-run differences are possible whatever the power state).
    weights = torch.linspace(1.0, 3.0, 26, device=device) if mode == "trainer" else None
    extra = [nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False), nn.AvgPool2d(2)] if mode == "trainer" else []
    model = nn.Sequential(nn.Conv2d(1, 16, 3, padding=1), nn.ReLU(), nn.Conv2d(16, 32, 3, padding=1), nn.ReLU(),
                          *extra, nn.Conv2d(32, 26, 1)).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    losses = []
    one_hot = nn.functional.one_hot(targets, 26).permute(0, 3, 1, 2).float()
    for _ in range(steps):
        if mode == "strict":  # nll_loss2d has no deterministic CUDA kernel; this elementwise form is deterministic
            loss = -(one_hot * nn.functional.log_softmax(model(images), dim=1)).sum(dim=1).mean()
        else:
            loss = nn.functional.cross_entropy(model(images), targets, weight=weights)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        losses.append(float(loss.item()))
    digest = hashlib.sha256()
    for key, value in sorted(model.state_dict().items()):
        digest.update(key.encode())
        digest.update(value.detach().cpu().contiguous().numpy().tobytes())
    return {"mode": mode, "steps": steps, "losses": losses, "weights_sha256": digest.hexdigest()}


def probe() -> dict:
    import torch

    results = {}
    for mode in ("strict", "trainer"):
        try:
            results[mode] = [run(mode), run(mode)]
        except RuntimeError as error:  # an op without a deterministic kernel under strict mode
            results[mode] = [{"mode": mode, "error": str(error)[:300], "weights_sha256": None, "losses": []}] * 2
    return {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "power": _power(),
            "torch": torch.__version__, "cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0),
            "runs": results,
            "within_state_repeatable": {mode: (runs[0]["weights_sha256"] == runs[1]["weights_sha256"]) if runs[0]["weights_sha256"] else None
                                        for mode, runs in results.items()}}


def compare(first: dict, second: dict) -> dict:
    modes: dict[str, dict] = {}
    out = {"power_states": [first["power"], second["power"]], "modes": modes}
    for mode in ("strict", "trainer"):
        a, b = first["runs"][mode][0], second["runs"][mode][0]
        if not a["weights_sha256"] or not b["weights_sha256"]:
            modes[mode] = {"comparable": False, "errors": [a.get("error"), b.get("error")]}
            continue
        modes[mode] = {
            "weights_identical": a["weights_sha256"] == b["weights_sha256"],
            "max_abs_loss_difference": max(abs(x - y) for x, y in zip(a["losses"], b["losses"], strict=True)),
            "within_state_repeatable": [first["within_state_repeatable"][mode], second["within_state_repeatable"][mode]]}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--compare", nargs=2, type=Path)
    args = parser.parse_args(argv)
    if args.compare:
        loaded = [json.loads(p.read_text(encoding="utf-8")) for p in args.compare]
        print(json.dumps(compare(*loaded), indent=2))
        return 0
    result = probe()
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(json.dumps({"power": result["power"], "within_state_repeatable": result["within_state_repeatable"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
