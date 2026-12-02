"""Read-only process telemetry and synthetic-only CPU A/B profiler for 3-D volumetric training.

All benchmarks run exclusively on in-memory or temporary synthetic tensors/arrays — never on
patient datasets or held-out test splits — and never mutate active training checkpoints,
``resume.pt``, Windows/WSL host settings, or thread policies of running processes.

Usage::

    python -m ml_training.volumetric_profile benchmark --output artifacts/profiling/volumetric_cpu_ab.json
    python -m ml_training.volumetric_profile telemetry --match volumetric_multichannel
    python -m ml_training.volumetric_profile analyze-run --execution artifacts/training/<run>/execution.json
"""

from __future__ import annotations

import argparse
import copy
import gc
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import torch
from monai.inferers import sliding_window_inference
from monai.losses import DiceCELoss
from monai.networks.nets import SegResNet

from ml_training.volumetric_multichannel import PatchStream


class CachedPatchStream(PatchStream):
    """Future-run candidate PatchStream that caches bounded read-only mmap handles per volume.

    Sampling order, random number consumption, cropping, padding, flips, and intensity jitter
    are intentionally identical to :class:`ml_training.volumetric_multichannel.PatchStream`.
    """

    def __init__(
        self,
        entries: list[dict[str, Any]],
        patch: tuple[int, int, int],
        foreground_probability: float,
        total: int,
        seed: int,
        offset: int = 0,
        *,
        max_open_handles: int = 64,
    ) -> None:
        super().__init__(entries, patch, foreground_probability, total, seed, offset)
        if max_open_handles < 1:
            raise ValueError("max_open_handles must be >= 1")
        self.max_open_handles = int(max_open_handles)
        self._handles: OrderedDict[int, tuple[np.ndarray, np.ndarray]] = OrderedDict()

    def _open_pair(self, which: int) -> tuple[np.ndarray, np.ndarray]:
        pair = self._handles.get(which)
        if pair is not None:
            self._handles.move_to_end(which)
            return pair
        entry = self.entries[which]
        pair = (
            np.load(entry["image"], mmap_mode="r"),
            np.load(entry["mask"], mmap_mode="r"),
        )
        self._handles[which] = pair
        while len(self._handles) > self.max_open_handles:
            self._handles.popitem(last=False)
        return pair

    def close(self) -> None:
        self._handles.clear()

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        rng = np.random.default_rng([self.seed, int(index) + self.offset])
        which = int(rng.integers(len(self.entries)))
        coords = self.coords[which]
        image, mask = self._open_pair(which)
        shape = mask.shape
        center = None
        if coords and rng.random() < self.foreground_probability:
            labels = sorted(coords)
            points = coords[labels[int(rng.integers(len(labels)))]]
            center = points[int(rng.integers(len(points)))]
        slices = []
        for axis, (length, size) in enumerate(zip(shape, self.patch)):
            room = max(0, int(length) - size)
            start = (
                int(np.clip(int(center[axis]) - size // 2, 0, room))
                if center is not None
                else int(rng.integers(room + 1))
            )
            slices.append(slice(start, start + size))
        image_patch = np.asarray(image[(slice(None), *slices)], dtype=np.float32)
        mask_patch = np.asarray(mask[tuple(slices)], dtype=np.int64)
        padding = [
            (max(0, size - have) // 2, max(0, size - have) - max(0, size - have) // 2)
            for size, have in zip(self.patch, mask_patch.shape)
        ]
        if any(before or after for before, after in padding):
            image_patch = np.pad(image_patch, [(0, 0), *padding], mode="constant")
            mask_patch = np.pad(mask_patch, padding, mode="constant")
        for axis in range(3):
            if rng.random() < 0.5:
                image_patch = np.flip(image_patch, axis=axis + 1)
                mask_patch = np.flip(mask_patch, axis=axis)
        scale = rng.uniform(0.9, 1.1, size=(image_patch.shape[0], 1, 1, 1)).astype(np.float32)
        shift = rng.uniform(-0.1, 0.1, size=(image_patch.shape[0], 1, 1, 1)).astype(np.float32)
        image_patch = image_patch * scale + shift
        return (
            torch.from_numpy(np.ascontiguousarray(image_patch)),
            torch.from_numpy(np.ascontiguousarray(mask_patch)[None]),
        )


def _rss_mib() -> float:
    return round(psutil.Process(os.getpid()).memory_info().rss / (1024**2), 2)


def _build_segresnet(
    *,
    in_channels: int = 1,
    out_channels: int = 3,
    init_filters: int = 16,
    blocks_down: tuple[int, ...] = (1, 2, 2, 4),
    blocks_up: tuple[int, ...] = (1, 1, 1),
    dropout: float = 0.2,
    seed: int = 20261123,
) -> SegResNet:
    torch.manual_seed(seed)
    return SegResNet(
        spatial_dims=3,
        init_filters=init_filters,
        in_channels=in_channels,
        out_channels=out_channels,
        blocks_down=blocks_down,
        blocks_up=blocks_up,
        dropout_prob=dropout,
    )


def _build_synthetic_cache(
    work_dir: Path,
    *,
    num_volumes: int = 12,
    volume_shape: tuple[int, int, int] = (96, 96, 64),
    seed: int = 20261123,
) -> list[dict[str, Any]]:
    rng = np.random.default_rng(seed)
    entries: list[dict[str, Any]] = []
    for idx in range(num_volumes):
        img = rng.standard_normal((1, *volume_shape)).astype(np.float16)
        msk = np.zeros(volume_shape, dtype=np.uint8)
        msk[20:44, 20:44, 16:36] = 1
        msk[28:36, 28:36, 20:28] = 2
        img_path = work_dir / f"syn_{idx:02d}_img.npy"
        msk_path = work_dir / f"syn_{idx:02d}_msk.npy"
        fg_path = work_dir / f"syn_{idx:02d}_fg.npz"
        np.save(img_path, img)
        np.save(msk_path, msk)
        np.savez(
            fg_path,
            **{
                "1": np.argwhere(msk == 1).astype(np.int32)[:2000],
                "2": np.argwhere(msk == 2).astype(np.int32)[:500],
            },
        )
        entries.append(
            {
                "case_id": f"syn_{idx:02d}",
                "image": str(img_path),
                "mask": str(msk_path),
                "coords": str(fg_path),
            }
        )
    return entries


def benchmark_patch_stream(
    *,
    num_volumes: int = 12,
    volume_shape: tuple[int, int, int] = (96, 96, 64),
    patch_size: tuple[int, int, int] = (80, 80, 80),
    samples: int = 200,
    seed: int = 20261123,
    max_open_handles: int = 64,
) -> dict[str, Any]:
    """Compare baseline PatchStream against CachedPatchStream with bit-for-bit parity checks."""
    with tempfile.TemporaryDirectory(prefix="medtwin_volprof_") as tmp:
        entries = _build_synthetic_cache(
            Path(tmp),
            num_volumes=num_volumes,
            volume_shape=volume_shape,
            seed=seed,
        )
        baseline = PatchStream(entries, patch_size, 0.67, samples, seed)
        cached = CachedPatchStream(
            entries,
            patch_size,
            0.67,
            samples,
            seed,
            max_open_handles=max_open_handles,
        )
        try:
            # Verify bit-for-bit parity on the first min(16, samples) indices before timing.
            parity_checked = min(16, samples)
            exact_parity = True
            for idx in range(parity_checked):
                bi, bm = baseline[idx]
                ci, cm = cached[idx]
                if not (torch.equal(bi, ci) and torch.equal(bm, cm)):
                    exact_parity = False
                    break

            rss_before_base = _rss_mib()
            t0 = time.perf_counter()
            for idx in range(samples):
                _ = baseline[idx]
            base_s = time.perf_counter() - t0
            rss_after_base = _rss_mib()

            cached.close()
            rss_before_opt = _rss_mib()
            t1 = time.perf_counter()
            for idx in range(samples):
                _ = cached[idx]
            opt_s = time.perf_counter() - t1
            rss_after_opt = _rss_mib()
        finally:
            cached.close()
            gc.collect()

    return {
        "workload": "synthetic_patch_stream",
        "num_volumes": num_volumes,
        "volume_shape": list(volume_shape),
        "patch_size": list(patch_size),
        "samples": samples,
        "parity_checked_samples": parity_checked,
        "bit_exact_parity": exact_parity,
        "baseline_seconds": round(base_s, 4),
        "baseline_samples_per_sec": round(samples / max(base_s, 1e-9), 2),
        "cached_seconds": round(opt_s, 4),
        "cached_samples_per_sec": round(samples / max(opt_s, 1e-9), 2),
        "speedup_ratio": round(base_s / max(opt_s, 1e-9), 3),
        "rss_mib_baseline_delta": round(rss_after_base - rss_before_base, 2),
        "rss_mib_cached_delta": round(rss_after_opt - rss_before_opt, 2),
        "projected_epoch_400_samples_saved_seconds": round((base_s - opt_s) * (400.0 / samples), 3),
    }


def _run_train_steps(
    base_state: dict[str, torch.Tensor],
    images: torch.Tensor,
    masks: torch.Tensor,
    *,
    threads: int,
    steps: int,
    warmup: int,
    channels_last_3d: bool,
    bf16_autocast: bool,
    init_filters: int,
    blocks_down: tuple[int, ...],
    blocks_up: tuple[int, ...],
) -> tuple[dict[str, Any], torch.Tensor, float]:
    torch.set_num_threads(threads)
    net = _build_segresnet(
        init_filters=init_filters,
        blocks_down=blocks_down,
        blocks_up=blocks_up,
        dropout=0.0,  # disable dropout for deterministic parity check across configs
    )
    net.load_state_dict(copy.deepcopy(base_state))
    if channels_last_3d:
        net = net.to(memory_format=torch.channels_last_3d)
    net.train()
    opt = torch.optim.AdamW(net.parameters(), lr=3e-4, weight_decay=1e-5)
    loss_fn = DiceCELoss(to_onehot_y=True, softmax=True, batch=True)

    inp = images.to(memory_format=torch.channels_last_3d) if channels_last_3d else images.contiguous()

    # Deterministic first-step forward parity snapshot before optimizer mutates weights.
    with torch.no_grad():
        with torch.autocast(device_type="cpu", dtype=torch.bfloat16, enabled=bf16_autocast):
            ref_logits = net(inp).float().contiguous()
        ref_loss = float(loss_fn(ref_logits, masks).item())

    # Warmup steps (excluded from steady-state timing).
    for _ in range(warmup):
        opt.zero_grad(set_to_none=True)
        with torch.autocast(device_type="cpu", dtype=torch.bfloat16, enabled=bf16_autocast):
            logits = net(inp)
        loss = loss_fn(logits.float(), masks)
        loss.backward()
        opt.step()

    step_times: list[float] = []
    peak_rss = _rss_mib()
    for _ in range(steps):
        t0 = time.perf_counter()
        opt.zero_grad(set_to_none=True)
        with torch.autocast(device_type="cpu", dtype=torch.bfloat16, enabled=bf16_autocast):
            logits = net(inp)
        loss = loss_fn(logits.float(), masks)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 12.0)
        opt.step()
        step_times.append(time.perf_counter() - t0)
        peak_rss = max(peak_rss, _rss_mib())

    mean_s = float(statistics.mean(step_times))
    batch_size = int(images.shape[0])
    result = {
        "threads": threads,
        "channels_last_3d": channels_last_3d,
        "bf16_autocast": bf16_autocast,
        "steps": steps,
        "warmup": warmup,
        "mean_step_seconds": round(mean_s, 4),
        "min_step_seconds": round(min(step_times), 4),
        "max_step_seconds": round(max(step_times), 4),
        "examples_per_sec": round(batch_size / max(mean_s, 1e-9), 4),
        "projected_200_iter_epoch_seconds": round(mean_s * 200.0, 1),
        "peak_rss_mib": round(peak_rss, 2),
        "initial_loss": round(ref_loss, 6),
    }
    return result, ref_logits, ref_loss


def benchmark_training_configs(
    *,
    patch_size: tuple[int, int, int] = (80, 80, 80),
    batch_size: int = 2,
    thread_counts: tuple[int, ...] = (4, 6, 8, 12, 16),
    baseline_threads: int = 8,
    steps: int = 2,
    warmup: int = 1,
    init_filters: int = 16,
    blocks_down: tuple[int, ...] = (1, 2, 2, 4),
    blocks_up: tuple[int, ...] = (1, 1, 1),
    include_bf16: bool = True,
    seed: int = 20261123,
) -> dict[str, Any]:
    """Single-factor A/B benchmark of thread count, channels_last_3d, and CPU bf16 autocast."""
    orig_threads = torch.get_num_threads()
    max_logical = os.cpu_count() or 1
    candidates = sorted({t for t in thread_counts if 1 <= t <= max_logical} | {min(baseline_threads, max_logical)})
    effective_baseline = min(baseline_threads, max_logical)

    torch.manual_seed(seed)
    images = torch.randn((batch_size, 1, *patch_size), dtype=torch.float32)
    masks = torch.randint(0, 3, (batch_size, 1, *patch_size), dtype=torch.int64)
    base_net = _build_segresnet(
        init_filters=init_filters,
        blocks_down=blocks_down,
        blocks_up=blocks_up,
        dropout=0.0,
        seed=seed,
    )
    base_state = {k: v.detach().clone() for k, v in base_net.state_dict().items()}

    thread_results: list[dict[str, Any]] = []
    layout_and_dtype_results: list[dict[str, Any]] = []
    try:
        base_metrics, base_logits, base_loss = _run_train_steps(
            base_state,
            images,
            masks,
            threads=effective_baseline,
            steps=steps,
            warmup=warmup,
            channels_last_3d=False,
            bf16_autocast=False,
            init_filters=init_filters,
            blocks_down=blocks_down,
            blocks_up=blocks_up,
        )
        base_step_s = base_metrics["mean_step_seconds"]

        for tcount in candidates:
            if tcount == effective_baseline:
                entry = dict(base_metrics)
                entry["max_abs_logit_diff"] = 0.0
                entry["abs_loss_diff"] = 0.0
                entry["speedup_vs_baseline"] = 1.0
                entry["is_baseline"] = True
            else:
                entry, logits, loss = _run_train_steps(
                    base_state,
                    images,
                    masks,
                    threads=tcount,
                    steps=steps,
                    warmup=warmup,
                    channels_last_3d=False,
                    bf16_autocast=False,
                    init_filters=init_filters,
                    blocks_down=blocks_down,
                    blocks_up=blocks_up,
                )
                entry["max_abs_logit_diff"] = float((logits - base_logits).abs().max().item())
                entry["abs_loss_diff"] = float(abs(loss - base_loss))
                entry["speedup_vs_baseline"] = round(base_step_s / max(entry["mean_step_seconds"], 1e-9), 3)
                entry["is_baseline"] = False
            thread_results.append(entry)

        # Memory layout A/B at baseline threads
        cl_entry, cl_logits, cl_loss = _run_train_steps(
            base_state,
            images,
            masks,
            threads=effective_baseline,
            steps=steps,
            warmup=warmup,
            channels_last_3d=True,
            bf16_autocast=False,
            init_filters=init_filters,
            blocks_down=blocks_down,
            blocks_up=blocks_up,
        )
        cl_entry["variant"] = "channels_last_3d_fp32"
        cl_entry["max_abs_logit_diff"] = float((cl_logits - base_logits).abs().max().item())
        cl_entry["abs_loss_diff"] = float(abs(cl_loss - base_loss))
        cl_entry["speedup_vs_baseline"] = round(base_step_s / max(cl_entry["mean_step_seconds"], 1e-9), 3)
        layout_and_dtype_results.append(cl_entry)

        # CPU bfloat16 autocast A/B at baseline threads
        if include_bf16:
            try:
                bf_entry, bf_logits, bf_loss = _run_train_steps(
                    base_state,
                    images,
                    masks,
                    threads=effective_baseline,
                    steps=steps,
                    warmup=warmup,
                    channels_last_3d=False,
                    bf16_autocast=True,
                    init_filters=init_filters,
                    blocks_down=blocks_down,
                    blocks_up=blocks_up,
                )
                bf_entry["variant"] = "contiguous_cpu_bf16_autocast"
                bf_entry["max_abs_logit_diff"] = float((bf_logits - base_logits).abs().max().item())
                bf_entry["abs_loss_diff"] = float(abs(bf_loss - base_loss))
                bf_entry["speedup_vs_baseline"] = round(base_step_s / max(bf_entry["mean_step_seconds"], 1e-9), 3)
                layout_and_dtype_results.append(bf_entry)
            except Exception as exc:  # noqa: BLE001 - capture unsupported CPU bf16 cleanly
                layout_and_dtype_results.append(
                    {"variant": "contiguous_cpu_bf16_autocast", "status": "UNSUPPORTED", "error": f"{type(exc).__name__}: {exc}"}
                )
    finally:
        torch.set_num_threads(orig_threads)
        gc.collect()

    fastest_thread = min(thread_results, key=lambda item: item["mean_step_seconds"])
    return {
        "workload": "synthetic_segresnet_3d_train_step",
        "patch_size": list(patch_size),
        "batch_size": batch_size,
        "init_filters": init_filters,
        "blocks_down": list(blocks_down),
        "blocks_up": list(blocks_up),
        "baseline_threads": effective_baseline,
        "thread_scaling": thread_results,
        "fastest_thread_count": fastest_thread["threads"],
        "fastest_thread_speedup_vs_baseline": fastest_thread["speedup_vs_baseline"],
        "layout_and_dtype": layout_and_dtype_results,
    }


def benchmark_sliding_window(
    *,
    volume_shape: tuple[int, int, int] = (112, 112, 88),
    roi_size: tuple[int, int, int] = (80, 80, 80),
    overlap: float = 0.5,
    sw_batch_sizes: tuple[int, ...] = (1, 2, 4),
    threads: int = 8,
    init_filters: int = 16,
    blocks_down: tuple[int, ...] = (1, 2, 2, 4),
    blocks_up: tuple[int, ...] = (1, 1, 1),
    seed: int = 20261123,
) -> dict[str, Any]:
    """Benchmark validation sliding_window_inference across sw_batch_size with logit parity."""
    orig_threads = torch.get_num_threads()
    max_logical = os.cpu_count() or 1
    eff_threads = min(threads, max_logical)
    torch.set_num_threads(eff_threads)
    torch.manual_seed(seed)
    tensor = torch.randn((1, 1, *volume_shape), dtype=torch.float32)
    net = _build_segresnet(
        init_filters=init_filters,
        blocks_down=blocks_down,
        blocks_up=blocks_up,
        dropout=0.0,
        seed=seed,
    )
    net.eval()

    results: list[dict[str, Any]] = []
    ref_logits: torch.Tensor | None = None
    ref_seconds: float | None = None
    ordered_batches = sorted(set(sw_batch_sizes) | {2})
    try:
        # Ensure baseline sw_batch_size=2 runs first to establish reference.
        ordered_batches.remove(2)
        ordered_batches = [2, *ordered_batches]
        with torch.inference_mode():
            for sw_bs in ordered_batches:
                rss_before = _rss_mib()
                t0 = time.perf_counter()
                logits = sliding_window_inference(
                    tensor,
                    roi_size=roi_size,
                    sw_batch_size=sw_bs,
                    predictor=net,
                    overlap=overlap,
                    mode="gaussian",
                )
                elapsed = time.perf_counter() - t0
                rss_after = _rss_mib()
                if sw_bs == 2:
                    ref_logits = logits.clone()
                    ref_seconds = elapsed
                    max_diff = 0.0
                else:
                    assert ref_logits is not None
                    max_diff = float((logits - ref_logits).abs().max().item())
                assert ref_seconds is not None
                results.append(
                    {
                        "sw_batch_size": sw_bs,
                        "seconds_per_case": round(elapsed, 4),
                        "projected_42_val_cases_seconds": round(elapsed * 42.0, 1),
                        "speedup_vs_sw2": round(ref_seconds / max(elapsed, 1e-9), 3),
                        "max_abs_logit_diff_vs_sw2": max_diff,
                        "rss_mib_before": rss_before,
                        "rss_mib_after": rss_after,
                    }
                )
    finally:
        torch.set_num_threads(orig_threads)
        gc.collect()

    return {
        "workload": "synthetic_sliding_window_inference",
        "threads": eff_threads,
        "volume_shape": list(volume_shape),
        "roi_size": list(roi_size),
        "overlap": overlap,
        "results": sorted(results, key=lambda item: item["sw_batch_size"]),
    }


def _nvidia_smi_snapshot() -> dict[str, Any] | None:
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    parts = [part.strip() for part in proc.stdout.strip().splitlines()[0].split(",")]
    if len(parts) < 5:
        return None
    return {
        "temperature_c": float(parts[0]),
        "utilization_pct": float(parts[1]),
        "memory_used_mib": float(parts[2]),
        "memory_total_mib": float(parts[3]),
        "power_draw_w": float(parts[4]),
    }


def sample_process_telemetry(
    *,
    pid: int | None = None,
    match_substring: str | None = None,
    sample_interval_s: float = 0.5,
) -> dict[str, Any]:
    """Strictly read-only resource telemetry for matching processes and host CPU/RAM/GPU."""
    targets: list[psutil.Process] = []
    if pid is not None:
        targets.append(psutil.Process(pid))
    elif match_substring:
        needle = match_substring.lower()
        excluded_pids = {os.getpid(), os.getppid()}
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            if proc.pid in excluded_pids:
                continue
            try:
                cmd = " ".join(proc.info.get("cmdline") or [])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            if needle in cmd.lower():
                targets.append(proc)

    # Prime CPU percent measurement non-destructively.
    psutil.cpu_percent(interval=None, percpu=True)
    for proc in targets:
        try:
            proc.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    if sample_interval_s > 0:
        time.sleep(sample_interval_s)

    per_cpu = psutil.cpu_percent(interval=None, percpu=True)
    vm = psutil.virtual_memory()
    processes: list[dict[str, Any]] = []
    for proc in targets:
        try:
            with proc.oneshot():
                mem = proc.memory_info()
                io = proc.io_counters() if hasattr(proc, "io_counters") else None
                affinity = proc.cpu_affinity() if hasattr(proc, "cpu_affinity") else None
                processes.append(
                    {
                        "pid": proc.pid,
                        "name": proc.name(),
                        "status": proc.status(),
                        "cpu_percent": round(proc.cpu_percent(interval=None), 2),
                        "num_threads": proc.num_threads(),
                        "rss_mib": round(mem.rss / (1024**2), 2),
                        "vms_mib": round(mem.vms / (1024**2), 2),
                        "io_read_mib": round(io.read_bytes / (1024**2), 2) if io else None,
                        "io_write_mib": round(io.write_bytes / (1024**2), 2) if io else None,
                        "cpu_affinity_count": len(affinity) if affinity is not None else None,
                        "cmdline": proc.cmdline(),
                    }
                )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": {
            "logical_cores": os.cpu_count(),
            "physical_cores": psutil.cpu_count(logical=False),
            "system_cpu_percent_mean": round(float(statistics.mean(per_cpu)), 2) if per_cpu else None,
            "per_cpu_percent": [round(float(v), 1) for v in per_cpu],
            "ram_total_gib": round(vm.total / (1024**3), 2),
            "ram_available_gib": round(vm.available / (1024**3), 2),
            "ram_used_percent": round(vm.percent, 1),
            "gpu": _nvidia_smi_snapshot(),
        },
        "matched_processes": processes,
    }


def analyze_execution_log(execution_path: Path) -> dict[str, Any]:
    """Compute exact train/validation time breakdown and remaining ETA from execution.json."""
    data = json.loads(execution_path.read_text(encoding="utf-8"))
    epochs = data.get("epochs") or []
    cfg = data.get("config") or {}
    total_epochs = int(cfg.get("epochs") or len(epochs))
    validate_every = int(cfg.get("validate_every") or 5)
    split_counts = data.get("split_counts") or {}
    val_cases = int(split_counts.get("val") or 0)
    test_cases = int(split_counts.get("test") or 0)

    train_s = [float(e["train_seconds"]) for e in epochs if "train_seconds" in e]
    val_s = [float(e["validation_seconds"]) for e in epochs if "validation_seconds" in e]
    recent_train = train_s[-3:] if len(train_s) >= 3 else train_s
    recent_val = val_s[-2:] if len(val_s) >= 2 else val_s

    completed = len(epochs)
    remaining_epochs = max(0, total_epochs - completed)
    remaining_vals = sum(
        1 for ep in range(completed + 1, total_epochs + 1) if ep % validate_every == 0 or ep == total_epochs
    )
    train_rate = float(statistics.mean(recent_train)) if recent_train else 0.0
    val_rate = float(statistics.mean(recent_val)) if recent_val else 0.0
    test_est = (val_rate * (test_cases / val_cases)) if (val_cases > 0 and val_rate > 0 and test_cases > 0) else val_rate
    if data.get("execution_status") == "COMPLETE":
        eta_seconds = 0.0
    else:
        eta_seconds = remaining_epochs * train_rate + remaining_vals * val_rate + (
            0.0 if cfg.get("development_only") else test_est
        )

    total_train = sum(train_s)
    total_val = sum(val_s)
    total_elapsed = total_train + total_val
    return {
        "model_id": data.get("model_id"),
        "execution_status": data.get("execution_status"),
        "completed_epochs": completed,
        "total_epochs": total_epochs,
        "remaining_epochs": remaining_epochs,
        "remaining_validations": remaining_vals,
        "train_seconds_total": round(total_train, 1),
        "train_seconds_mean": round(float(statistics.mean(train_s)), 1) if train_s else None,
        "train_seconds_recent_mean": round(train_rate, 1) if recent_train else None,
        "validation_seconds_total": round(total_val, 1),
        "validation_seconds_mean": round(float(statistics.mean(val_s)), 1) if val_s else None,
        "validation_seconds_per_case": round((float(statistics.mean(val_s)) / val_cases), 2)
        if (val_s and val_cases > 0)
        else None,
        "validation_share_of_elapsed_pct": round(100.0 * total_val / total_elapsed, 1) if total_elapsed > 0 else 0.0,
        "estimated_remaining_seconds": round(eta_seconds, 1),
        "estimated_remaining_hours": round(eta_seconds / 3600.0, 2),
    }


def run_full_ab_benchmark(
    *,
    quick: bool = False,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Run all synthetic-only CPU A/B benchmarks and optionally save JSON report."""
    report = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic_only": True,
        "patient_data_accessed": False,
        "host_config_mutated": False,
        "torch_version": torch.__version__,
        "mkldnn_available": bool(torch.backends.mkldnn.is_available()),
        "openmp_available": bool(torch.backends.openmp.is_available()),
        "logical_cores": os.cpu_count(),
        "physical_cores": psutil.cpu_count(logical=False),
        "patch_stream": benchmark_patch_stream(
            num_volumes=8 if quick else 16,
            volume_shape=(64, 64, 48) if quick else (96, 96, 64),
            patch_size=(32, 32, 32) if quick else (80, 80, 80),
            samples=80 if quick else 400,
        ),
        "training_step": benchmark_training_configs(
            patch_size=(32, 32, 32) if quick else (80, 80, 80),
            batch_size=2,
            thread_counts=(4, 8) if quick else (4, 6, 8, 12, 14, 16),
            baseline_threads=8,
            steps=1 if quick else 2,
            warmup=1,
            init_filters=8 if quick else 16,
            blocks_down=(1, 1) if quick else (1, 2, 2, 4),
            blocks_up=(1,) if quick else (1, 1, 1),
        ),
        "sliding_window": benchmark_sliding_window(
            volume_shape=(48, 48, 40) if quick else (112, 112, 88),
            roi_size=(32, 32, 32) if quick else (80, 80, 80),
            sw_batch_sizes=(1, 2, 4),
            threads=8,
            init_filters=8 if quick else 16,
            blocks_down=(1, 1) if quick else (1, 2, 2, 4),
            blocks_up=(1,) if quick else (1, 1, 1),
        ),
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    bench = sub.add_parser("benchmark", help="Run synthetic-only CPU A/B benchmarks")
    bench.add_argument("--quick", action="store_true", help="Run small fast shapes for CI/smoke verification")
    bench.add_argument("--output", type=Path, help="Optional JSON file path to save results")

    tel = sub.add_parser("telemetry", help="Capture read-only telemetry of host and matching processes")
    tel.add_argument("--pid", type=int)
    tel.add_argument("--match", default="volumetric_multichannel")
    tel.add_argument("--interval", type=float, default=0.5)
    tel.add_argument("--output", type=Path)

    ana = sub.add_parser("analyze-run", help="Analyze train vs validation timing from execution.json")
    ana.add_argument("--execution", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "benchmark":
        result = run_full_ab_benchmark(quick=args.quick, output_path=args.output)
        print(json.dumps(result, indent=2))
        return 0
    if args.command == "telemetry":
        result = sample_process_telemetry(
            pid=args.pid,
            match_substring=None if args.pid is not None else args.match,
            sample_interval_s=args.interval,
        )
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 0
    result = analyze_execution_log(args.execution)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
