"""Database connection-pool observability (added 2026-11-15).

Records, per request route template, how long database connections are checked out, the peak number checked out,
pool-timeout counts and request latency. Aggregates only: route templates with numeric segments replaced by {id}; no
request bodies, query strings, identifiers or patient data. Read through GET /api/v1/system/db-pool, which exists only
when MEDTWIN_DB_POOL_METRICS=1 (local load testing); collection itself is cheap and always on.
"""
from __future__ import annotations

import re
import threading
import time
from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.engine import Engine

current_route: ContextVar[str] = ContextVar("medtwin_current_route", default="(outside a request)")
_lock = threading.Lock()
_state: dict = {}


def reset() -> None:
    with _lock:
        _state.clear()
        _state.update(checked_out=0, max_checked_out=0, checkouts=0, timeouts=0, holds={}, requests={}, active_requests=0, max_active_requests=0)


reset()


def route_template(path: str) -> str:
    return re.sub(r"/\d+(?=/|$)", "/{id}", path)


def _add(table: dict, key: str, seconds: float) -> None:
    row = table.setdefault(key, [0, 0.0, 0.0])
    row[0] += 1
    row[1] += seconds
    row[2] = max(row[2], seconds)


def attach(engine: Engine) -> None:
    @event.listens_for(engine, "checkout")
    def _checkout(dbapi_connection, record, proxy):  # noqa: ARG001
        record.info["medtwin_checkout"] = (time.perf_counter(), current_route.get())
        with _lock:
            _state["checked_out"] += 1
            _state["checkouts"] += 1
            _state["max_checked_out"] = max(_state["max_checked_out"], _state["checked_out"])

    @event.listens_for(engine, "checkin")
    def _checkin(dbapi_connection, record):  # noqa: ARG001
        started = record.info.pop("medtwin_checkout", None)
        with _lock:
            _state["checked_out"] = max(0, _state["checked_out"] - 1)
            if started:
                _add(_state["holds"], started[1], time.perf_counter() - started[0])


def request_started() -> None:
    with _lock:
        _state["active_requests"] += 1
        _state["max_active_requests"] = max(_state["max_active_requests"], _state["active_requests"])


def request_finished(route: str, seconds: float, pool_timeout: bool) -> None:
    with _lock:
        _state["active_requests"] = max(0, _state["active_requests"] - 1)
        _add(_state["requests"], route, seconds)
        if pool_timeout:
            _state["timeouts"] += 1


def snapshot(engine: Engine | None = None, top: int = 15) -> dict:
    def table(rows: dict) -> list[dict]:
        ordered = sorted(rows.items(), key=lambda item: item[1][1], reverse=True)[:top]
        return [{"route": route, "count": row[0], "total_s": round(row[1], 3), "mean_s": round(row[1] / row[0], 4), "max_s": round(row[2], 3)}
                for route, row in ordered]
    with _lock:
        result = {key: _state[key] for key in ("checked_out", "max_checked_out", "checkouts", "timeouts", "active_requests", "max_active_requests")}
        result["connection_holds_by_route"] = table(_state["holds"])
        result["requests_by_route"] = table(_state["requests"])
    if engine is not None:
        pool = engine.pool
        result["pool"] = {"size": getattr(pool, "size", lambda: None)(), "overflow": getattr(pool, "overflow", lambda: None)(),
                          "checked_out_now": getattr(pool, "checkedout", lambda: None)(), "status": pool.status()}
    return result
