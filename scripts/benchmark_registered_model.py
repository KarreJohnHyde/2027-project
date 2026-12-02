"""Bounded offline 2-D inference benchmark on one declared applicable, de-identified input."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def summarize(milliseconds):
    if not milliseconds or any(not math.isfinite(v) or v < 0 for v in milliseconds): raise ValueError("FINITE_TIMINGS_REQUIRED")
    values = sorted(milliseconds)
    return {"n":len(values), "p50_ms":statistics.median(values), "p95_ms":values[math.ceil(.95*len(values))-1], "max_ms":values[-1]}


class PeakRSS:
    """Observed host RSS sampled at 20 Hz, distinct from CUDA allocator peak."""
    def __enter__(self):
        import psutil
        self.process=psutil.Process();self.peak=self.process.memory_info().rss;self.error=None;self.stop=threading.Event()
        def sample():
            try:
                while not self.stop.wait(.05): self.peak=max(self.peak,self.process.memory_info().rss)
            except Exception as exc: self.error=type(exc).__name__
        self.thread=threading.Thread(target=sample,name="bounded-rss-sampler",daemon=True);self.thread.start();return self
    def __exit__(self,kind,value,trace):
        self.stop.set();self.thread.join(timeout=2);self.peak=max(self.peak,self.process.memory_info().rss)
        if kind is None and self.error: raise RuntimeError("RSS_MONITOR_FAILED")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--confirmed-applicable-deidentified-input", action="store_true")
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.confirmed_applicable_deidentified_input or not 0 <= args.warmups <= 5 or not 2 <= args.iterations <= 20 or args.output.exists():
        parser.error("Explicit input confirmation, bounded runs and a new output path are required")
    if not args.input.is_file() or args.input.stat().st_size > 32*1024**2: parser.error("Bounded raster required")
    from PIL import Image
    with Image.open(args.input) as image:
        if not 0 < image.width*image.height <= 32_000_000: parser.error("Decoded pixel budget exceeded")
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from app.services import model_registry, model_inference
    import torch
    import psutil
    began = time.perf_counter(); model = model_registry.get_model(args.model_id)
    if not model or model.get("inference_input", "image_2d") != "image_2d" or not model_inference.research_gate(model)["allowed"]:
        raise ValueError("ELIGIBLE_REGISTERED_2D_RESEARCH_MODEL_REQUIRED")
    verification_ms = (time.perf_counter()-began)*1000
    gate_started = time.perf_counter()
    applicability = model_inference.check_distribution(model, args.input)
    initialization_and_applicability_ms = (time.perf_counter()-gate_started)*1000
    synchronize = torch.cuda.synchronize if torch.cuda.is_available() else lambda: None
    def measure():
        synchronize(); start = time.perf_counter(); output = model_inference.run_model(model, args.input); synchronize()
        return output, (time.perf_counter()-start)*1000
    memory_before = psutil.Process().memory_info().rss
    if torch.cuda.is_available(): torch.cuda.reset_peak_memory_stats()
    output, cold = measure()
    for _ in range(args.warmups): measure()
    samples = []
    with PeakRSS() as memory:
        for _ in range(args.iterations):
            if time.perf_counter()-began > 300: raise TimeoutError("BENCHMARK_TIME_BUDGET")
            output, duration = measure(); samples.append(duration)
    with args.input.open("rb") as handle: source_sha = hashlib.file_digest(handle, "sha256").hexdigest()
    result = {"schema_version":"medtwin.inference-benchmark.v1", "model_id":args.model_id,
              "checkpoint_sha256":model["artifact_bundle"]["checkpoint_sha256"], "input_sha256":source_sha,
              "artifact_verification_ms":verification_ms, "initialization_and_applicability_ms":initialization_and_applicability_ms,
              "first_prediction_after_applicability_ms":cold, "applicability_status":applicability["status"],
              "warm":summarize(samples), "warmups":args.warmups,
              "rss_before_bytes":memory_before, "rss_after_bytes":psutil.Process().memory_info().rss,
              "rss_peak_observed_during_warm_samples_bytes":memory.peak,"rss_sampling_interval_ms":50,
              "cuda_peak_allocated_bytes":torch.cuda.max_memory_allocated() if torch.cuda.is_available() else None,
              "python":platform.python_version(), "torch":torch.__version__, "threads":torch.get_num_threads(),
              "hardware":{"platform":platform.platform(),"logical_cpus":os.cpu_count(),"gpu":torch.cuda.get_device_name(0) if torch.cuda.is_available() else None},
              "output_type":output.get("type"), "task":model.get("task"), "clinical_accuracy_measured":False, "registry_modified":False,
              "serving_source_sha256":{str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/"backend/app/services/model_inference.py",ROOT/"backend/app/services/model_registry.py",ROOT/"backend/app/services/imaging_readers.py"]}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2)
    print(json.dumps(result))


if __name__ == "__main__": main()
