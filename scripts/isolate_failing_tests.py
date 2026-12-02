"""Rerun the failing core-python tests of a verification run in isolation, with the runner's environment and memory telemetry.

Usage: python scripts/isolate_failing_tests.py <run>/core-python-junit.xml <out-dir> [--no-admission]
--no-admission sets MEDTWIN_MIN_AVAILABLE_MEMORY_MIB=0 (the operator's documented "disabled" value) to test whether the
memory admission floor alone explains a failure. It is a diagnostic only; it is never used for evidence runs.
"""
import json
import os
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_verification_package as rv  # noqa: E402

junit, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
ids = []
for case in ET.parse(junit).iter("testcase"):
    if case.find("failure") is not None or case.find("error") is not None:
        module = case.get("classname").replace(".", "/")
        ids.append(f"{module}.py::{case.get('name')}")
env = {**os.environ, "ENVIRONMENT": "test", "SECRET_KEY": rv.CI_SECRET, "DEV_SEED_ENABLED": "false", "CUDA_VISIBLE_DEVICES": "-1"}
config = ROOT / ".cache/master-directive-admission-pg.json"
if config.is_file():
    env["MEDTWIN_TEST_POSTGRES_URL"] = json.loads(config.read_text(encoding="utf-8-sig"))["url"]
mode = "no-admission" if "--no-admission" in sys.argv else "default-admission"
if mode == "no-admission":
    env["MEDTWIN_MIN_AVAILABLE_MEMORY_MIB"] = "0"
samples, stop = [], threading.Event()


def sample():
    while not stop.is_set():
        samples.append(round(psutil.virtual_memory().available / 2**20))
        stop.wait(1.0)


thread = threading.Thread(target=sample, daemon=True)
thread.start()
started = time.time()
result = subprocess.run([sys.executable, "-m", "pytest", *ids, "-q", "-p", "no:cacheprovider", "-rfE",
                         "--basetemp", str(out / f"tmp-{mode}"), "--junitxml", str(out / f"junit-{mode}.xml")],
                        cwd=ROOT, env=env, capture_output=True, text=True)
stop.set()
thread.join()
(out / f"pytest-{mode}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
summary = {"mode": mode, "tests": ids, "exit_code": result.returncode, "seconds": round(time.time() - started, 1),
           "available_mib_min": min(samples), "available_mib_median": sorted(samples)[len(samples) // 2], "samples": len(samples),
           "tail": result.stdout.strip().splitlines()[-1]}
(out / f"summary-{mode}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps({key: summary[key] for key in summary if key != "tests"}))
