"""Bounded process-local timings. Never records concrete URLs, bodies or source values."""
from __future__ import annotations

from collections import OrderedDict, deque
from contextlib import contextmanager
from contextvars import ContextVar
import math
import threading
import time
from functools import wraps

_lock = threading.Lock()
_samples: OrderedDict[str, deque] = OrderedDict()
_trace: ContextVar[dict | None] = ContextVar("processing_timings", default=None)
STAGES = frozenset({"storage", "analysis", "ocr", "extraction", "preprocessing", "inference", "artifact_verification", "persistence", "handler"})
MAX_SERIES, MAX_SAMPLES = 256, 256


def record(name: str, seconds: float, *, failed: bool = False) -> None:
    if not math.isfinite(seconds) or seconds < 0:
        return
    with _lock:
        if name not in _samples:
            if len(_samples) >= MAX_SERIES:
                _samples.popitem(last=False)
            _samples[name] = deque(maxlen=MAX_SAMPLES)
        _samples.move_to_end(name)
        _samples[name].append((round(seconds * 1000, 3), failed))


@contextmanager
def capture():
    trace: dict = {"schema_version": "medtwin.processing-timings.v1", "inclusive_nested_timings": True, "stages": {}}
    token = _trace.set(trace)
    try:
        yield trace
    finally:
        _trace.reset(token)


@contextmanager
def span(stage: str):
    if stage not in STAGES:
        raise ValueError("UNKNOWN_TIMING_STAGE")
    started, failed = time.perf_counter(), False
    try:
        yield
    except BaseException:
        failed = True
        raise
    finally:
        duration = time.perf_counter() - started
        record("stage:" + stage, duration, failed=failed)
        trace = _trace.get()
        if trace is not None:
            entry = trace["stages"].setdefault(stage, {"calls": 0, "milliseconds": 0, "failures": 0})
            entry["calls"] += 1
            entry["milliseconds"] = round(entry["milliseconds"] + duration * 1000, 3)
            entry["failures"] += int(failed)


def snapshot() -> dict:
    with _lock:
        rows = [(key, list(values)) for key, values in _samples.items()]
    result = []
    for name, samples in rows:
        values = sorted(v for v, _ in samples)
        result.append({"series": name, "samples": len(values), "failures": sum(f for _, f in samples),
                       "p50_ms": values[(len(values) - 1) // 2],
                       "p95_ms": values[math.ceil(.95 * len(values)) - 1], "max_ms": values[-1]})
    return {"schema_version": "medtwin.performance.v1", "scope": "PROCESS_LOCAL_BOUNDED_RECENT_SAMPLES",
            "maximum_series": MAX_SERIES, "maximum_samples_per_series": MAX_SAMPLES, "series": result,
            "timings_are_not_clinical_accuracy": True}


def timed(stage: str):
    def decorate(function):
        @wraps(function)
        def measured(*args, **kwargs):
            with span(stage):
                return function(*args, **kwargs)
        return measured
    return decorate


class PerformanceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started, status = time.perf_counter(), 500
        async def timed_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                from starlette.datastructures import MutableHeaders
                MutableHeaders(scope=message).append("Server-Timing", f"app;dur={(time.perf_counter()-started)*1000:.2f}")
            await send(message)
        try:
            await self.app(scope, receive, timed_send)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            # route.path is a developer-defined template, never the concrete URL/query.
            method = scope.get("method") if scope.get("method") in {"GET", "POST", "PATCH", "PUT", "DELETE", "HEAD", "OPTIONS"} else "OTHER"
            record(f"http:{method}:{route}:{status // 100}xx", time.perf_counter()-started, failed=status >= 500)
