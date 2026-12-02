"""Check actual native pools in fresh CPU-only processes, not environment mirrors."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("budget", ["1", "2"])
def test_fresh_numeric_pools_obey_budget_and_keep_same_result(budget):
    code = '''
import json
from app.services.native_runtime import configure_native_threads
configure_native_threads()
import numpy as np
import torch
from threadpoolctl import threadpool_info
a = np.arange(4096, dtype=np.float64).reshape(64,64)/4096
result = a @ a.T
t = torch.tensor(a) @ torch.tensor(a).T
print(json.dumps({"pools": [(p["internal_api"],p["num_threads"]) for p in threadpool_info()],
                  "torch_threads":torch.get_num_threads(),"parity":bool(np.allclose(result,t.numpy(),rtol=1e-12,atol=1e-12)),
                  "sum":float(result.sum())}))
'''
    result = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=60,
        env={**os.environ, "MEDTWIN_NATIVE_THREADS": budget, "OPENBLAS_NUM_THREADS":"16", "OMP_NUM_THREADS":"16", "MKL_NUM_THREADS":"16", "CUDA_VISIBLE_DEVICES":"-1"})
    assert result.returncode == 0, result.stderr
    measured = json.loads(result.stdout.strip().splitlines()[-1])
    assert measured["pools"] and all(count <= int(budget) for _, count in measured["pools"])
    assert measured["torch_threads"] <= int(budget) and measured["parity"]
    # Sum_ij(A A^T)_ij = Sum_k(Sum_i A_ik)^2; independent exact integer sums.
    expected = sum((129024+64*k)**2 for k in range(64)) / 4096**2
    assert measured["sum"] == pytest.approx(expected, rel=1e-12)


def test_telemetry_router_does_not_import_torch_at_module_load():
    code = '''
import importlib.abc,sys
class RefuseTorch(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname == "torch": raise AssertionError("eager optional ML import")
sys.meta_path.insert(0,RefuseTorch())
import app.routers.system
assert "torch" not in sys.modules
'''
    result = subprocess.run([sys.executable,"-c",code],cwd=BACKEND,capture_output=True,text=True,timeout=60)
    assert result.returncode == 0, result.stderr
