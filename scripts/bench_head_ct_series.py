"""Time the native head CT series inference path outside HTTP, at several PyTorch thread counts.

Runs the application's own code (series assembly, geometry checks, per-slice applicability score and
classification) on the local public control series that scripts/prepare_e2e_ct_series.py writes to the
git-ignored .cache folder, optionally while N busy-loop processes load the CPU (the browser suite's
contention condition). Prints and optionally saves timings only; no image content or model output.

    python scripts/bench_head_ct_series.py --threads 16,4,2 --burners 12 --out artifacts/.../bench.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERIES = ROOT / ".cache/e2e-controls/cq500-head-ct-series"
BURNER = "import time, sys\nend = time.time() + float(sys.argv[1])\nx = 0\nwhile time.time() < end:\n    x = (x * 1103515245 + 12345) % 2147483648\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--threads", default="0", help="Comma-separated torch thread counts; 0 keeps the default.")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--burners", type=int, default=0)
    parser.add_argument("--model", default="brain_ct_rsna_ich_classifier")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
    sys.path.insert(0, str(ROOT / "backend"))
    import torch

    from app.services import model_inference as mi
    from app.services.dicom_series import assemble_series

    paths = sorted(SERIES.glob("*.dcm"))
    if len(paths) < 3:
        print(f"No control series in {SERIES}; run scripts/prepare_e2e_ct_series.py first.")
        return 2
    default_threads = torch.get_num_threads()
    model = mi.get_model(args.model)
    started = time.perf_counter()
    report = assemble_series(paths, None, load_pixels=True)
    assembly_s = time.perf_counter() - started
    prepared = mi.prepare_series(model, report, "HEAD_CT_SERIES")
    started = time.perf_counter()
    mi.load_model(model)
    load_s = time.perf_counter() - started
    burners = [subprocess.Popen([sys.executable, "-c", BURNER, "3600"]) for _ in range(args.burners)]
    rows = []
    try:
        time.sleep(2 if burners else 0)
        for threads in [int(value) for value in args.threads.split(",")]:
            os.environ["MEDTWIN_TORCH_THREADS"] = str(threads)
            torch.set_num_threads(threads or default_threads)
            for attempt in range(args.repeat):
                started = time.perf_counter()
                output = mi.run_head_ct_series(model, prepared)
                seconds = time.perf_counter() - started
                rows.append({"torch_threads": torch.get_num_threads(), "attempt": attempt + 1, "seconds": round(seconds, 2),
                             "slices": len(output["slices"]), "seconds_per_slice": round(seconds / len(output["slices"]), 3),
                             "slices_analysed": output["slices_analysed"]})
                print(json.dumps(rows[-1]), flush=True)
    finally:
        for process in burners:
            process.kill()
    result = {"measured_at": datetime.now(timezone.utc).isoformat(), "model_id": args.model, "machine": platform.processor(),
              "logical_cpus": os.cpu_count(), "torch_default_threads": default_threads, "busy_loop_processes": args.burners,
              "series_slices": len(paths), "assembly_seconds": round(assembly_s, 2), "model_load_seconds": round(load_s, 2), "runs": rows}
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
