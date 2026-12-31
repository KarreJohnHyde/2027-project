"""CPU-only unit tests for ml_training.volumetric_profile (synthetic data only)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import torch

from ml_training.volumetric_profile import (
    CachedPatchStream,
    analyze_execution_log,
    benchmark_patch_stream,
    benchmark_sliding_window,
    benchmark_training_configs,
    run_full_ab_benchmark,
    sample_process_telemetry,
)


def test_cached_patch_stream_is_bit_exact_with_eviction(tmp_path: Path) -> None:
    report = benchmark_patch_stream(
        num_volumes=6,
        volume_shape=(40, 40, 32),
        patch_size=(24, 24, 24),
        samples=24,
        seed=20261123,
        max_open_handles=2,  # forces LRU eviction while verifying exact tensor parity
    )
    assert report["bit_exact_parity"] is True
    assert report["parity_checked_samples"] == 16
    assert report["baseline_seconds"] >= 0.0
    assert report["cached_seconds"] >= 0.0
    assert report["speedup_ratio"] > 0.0


def test_cached_patch_stream_rejects_invalid_handle_limit(tmp_path: Path) -> None:
    try:
        CachedPatchStream([], (16, 16, 16), 0.5, 4, 1, max_open_handles=0)
    except ValueError as exc:
        assert "max_open_handles" in str(exc)
    else:
        raise AssertionError("Expected ValueError for max_open_handles=0")


def test_quick_ab_benchmark_restores_threads_and_writes_json(tmp_path: Path) -> None:
    before_threads = torch.get_num_threads()
    out_file = tmp_path / "bench.json"
    report = run_full_ab_benchmark(quick=True, output_path=out_file)
    assert torch.get_num_threads() == before_threads
    assert out_file.is_file()
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert loaded["synthetic_only"] is True
    assert loaded["patient_data_accessed"] is False
    assert loaded["host_config_mutated"] is False
    assert loaded["patch_stream"]["bit_exact_parity"] is True
    assert len(loaded["training_step"]["thread_scaling"]) >= 1
    assert any(item.get("variant") == "channels_last_3d_fp32" for item in loaded["training_step"]["layout_and_dtype"])
    assert len(loaded["sliding_window"]["results"]) == 3
    for row in loaded["sliding_window"]["results"]:
        assert row["max_abs_logit_diff_vs_sw2"] < 1e-4


def test_training_and_sliding_window_numeric_parity() -> None:
    tr = benchmark_training_configs(
        patch_size=(16, 16, 16),
        batch_size=1,
        thread_counts=(2, 4),
        baseline_threads=4,
        steps=1,
        warmup=0,
        init_filters=8,
        blocks_down=(1, 1),
        blocks_up=(1,),
        include_bf16=False,
    )
    for row in tr["thread_scaling"]:
        assert row["max_abs_logit_diff"] < 1e-4
    cl = [row for row in tr["layout_and_dtype"] if row["variant"] == "channels_last_3d_fp32"][0]
    assert cl["max_abs_logit_diff"] < 1e-4

    sw = benchmark_sliding_window(
        volume_shape=(24, 24, 24),
        roi_size=(16, 16, 16),
        sw_batch_sizes=(1, 2),
        threads=4,
        init_filters=8,
        blocks_down=(1, 1),
        blocks_up=(1,),
    )
    assert len(sw["results"]) == 2
    for row in sw["results"]:
        assert row["max_abs_logit_diff_vs_sw2"] < 1e-4


def test_sample_process_telemetry_reads_own_pid() -> None:
    snap = sample_process_telemetry(pid=os.getpid(), sample_interval_s=0.05)
    assert snap["host"]["logical_cores"] >= 1
    assert snap["host"]["ram_total_gib"] > 0
    assert len(snap["matched_processes"]) == 1
    assert snap["matched_processes"][0]["pid"] == os.getpid()


def test_analyze_execution_log_computes_split_and_eta(tmp_path: Path) -> None:
    ex = tmp_path / "execution.json"
    ex.write_text(
        json.dumps(
            {
                "model_id": "test_vol",
                "execution_status": "RUNNING",
                "split_counts": {"train": 100, "val": 20, "test": 20},
                "config": {"epochs": 10, "validate_every": 5, "development_only": False},
                "epochs": [
                    {"epoch": 1, "train_seconds": 100.0},
                    {"epoch": 2, "train_seconds": 100.0},
                    {"epoch": 3, "train_seconds": 100.0},
                    {"epoch": 4, "train_seconds": 100.0},
                    {"epoch": 5, "train_seconds": 100.0, "validation_seconds": 200.0},
                ],
            }
        ),
        encoding="utf-8",
    )
    summary = analyze_execution_log(ex)
    assert summary["completed_epochs"] == 5
    assert summary["remaining_epochs"] == 5
    assert summary["remaining_validations"] == 1
    assert summary["validation_seconds_per_case"] == 10.0
    assert summary["estimated_remaining_seconds"] == 900.0  # 5*100 + 1*200 + 1*200 test


def test_cached_ct_statistics_from_resume_and_identity_compatibility(tmp_path: Path) -> None:
    from dataclasses import asdict
    from ml_training.volumetric_multichannel import Config, _cached_ct_statistics_from_resume

    resume_path = tmp_path / "resume.pt"
    assert _cached_ct_statistics_from_resume(resume_path, "sha_a", "v1", 20261119) is None

    torch.save(
        {
            "epoch": 39,
            "identity": {
                "intensity": "ct",
                "manifest_sha256": "sha_a",
                "dataset_version": "v1",
                "seed": 20261119,
                "ct_clip_hu": [-95.25, 215.75],
                "ct_mean": 54.1234,
                "ct_std": 38.5678,
            },
        },
        resume_path,
    )
    cached = _cached_ct_statistics_from_resume(resume_path, "sha_a", "v1", 20261119)
    assert cached == ((-95.25, 215.75), 54.1234, 38.5678)
    assert _cached_ct_statistics_from_resume(resume_path, "sha_other", "v1", 20261119) is None
    assert _cached_ct_statistics_from_resume(resume_path, "sha_a", "v1", 999) is None

    cfg = Config(
        manifest_path=tmp_path / "manifest.json",
        output_dir=tmp_path / "out",
        model_id="ct_pancreas_tumour_segresnet_cpu_r1",
        channel_names=("CT",),
        memory_format="channels_last_3d",
        cache_mmap_handles=64,
    )
    excluded = ("workers", "device", "cache_dir", "registry_path", "memory_format", "cache_mmap_handles")
    from ml_training.volumetric_multichannel import V9_OPT_IN_DEFAULTS

    # Mirrors fit_training: the V9 opt-in settings join the identity only when changed from their defaults.
    ident = {k: (str(v) if isinstance(v, Path) else v) for k, v in asdict(cfg).items()
             if k not in excluded and not (k in V9_OPT_IN_DEFAULTS and v == V9_OPT_IN_DEFAULTS[k])} | {
        "manifest_sha256": "sha_a",
        "dataset_version": "v1",
    }
    assert "memory_format" not in ident
    assert "cache_mmap_handles" not in ident
    assert not set(V9_OPT_IN_DEFAULTS) & set(ident)
    assert len(ident) == 36
