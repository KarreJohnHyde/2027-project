"""The verification package's resource sampler survives platforms where psutil reports no disk counters."""
import json
from types import SimpleNamespace

import psutil

from scripts.run_verification_package import ResourceSampler


def _run_one_sample(tmp_path, monkeypatch, counters):
    monkeypatch.setattr(psutil, "disk_io_counters", lambda: counters)
    monkeypatch.setattr(psutil, "cpu_percent", lambda _interval=None: 12.5)
    path = tmp_path / "resources.jsonl"
    sampler = ResourceSampler(path, interval=0.01)
    sampler.start()
    for _ in range(500):
        if path.is_file() and path.read_text(encoding="utf-8").strip():
            break
        sampler.join(0.01)
    sampler.stop_event.set()
    sampler.join(5)
    assert not sampler.is_alive()
    return json.loads(path.read_text(encoding="utf-8").splitlines()[0])


def test_missing_disk_counters_are_recorded_as_none_and_sampling_continues(tmp_path, monkeypatch):
    sample = _run_one_sample(tmp_path, monkeypatch, None)
    assert sample["disk_read_mb_s"] is None and sample["disk_write_mb_s"] is None
    assert sample["cpu_percent"] == 12.5 and sample["ram_available_gb"] > 0


def test_disk_rates_are_still_computed_when_counters_exist(tmp_path, monkeypatch):
    sample = _run_one_sample(tmp_path, monkeypatch, SimpleNamespace(read_bytes=0, write_bytes=0))
    assert sample["disk_read_mb_s"] == 0.0 and sample["disk_write_mb_s"] == 0.0
