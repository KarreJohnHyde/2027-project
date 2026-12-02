"""Set BLAS/OpenMP thread defaults before API/worker numeric-library imports.

MEDTWIN_NATIVE_THREADS is a process environment setting (default 1, 0 means
operator-managed). Positive values override inherited BLAS/OpenMP defaults so
separate workers cannot each silently create one thread per host core. PyTorch's
per-calling-thread inference setting remains managed by torch_runtime.
OpenCV, ITK, ONNX and other pools require their own measured controls.
"""
import logging
import os

_THREAD_VARIABLES = ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                     "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")


def configure_native_threads() -> dict:
    raw = os.getenv("MEDTWIN_NATIVE_THREADS", "1").strip()
    try:
        count = int(raw)
        if count < 0: raise ValueError
    except ValueError:
        logging.getLogger(__name__).warning("Invalid MEDTWIN_NATIVE_THREADS; using one native thread")
        count = 1
    if count:
        for variable in _THREAD_VARIABLES:
            os.environ[variable] = str(count)
        os.environ["OMP_DYNAMIC"] = "FALSE"
        os.environ["MKL_DYNAMIC"] = "FALSE"
    return {"native_threads": count or "OPERATOR_MANAGED", "scope": "PROCESS_STARTUP_ONLY"}
