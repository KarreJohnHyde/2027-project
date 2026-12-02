"""META-09 read-only governance status for one model, served from an offline snapshot.

The candidate lifecycle and input-drift stores are never imported or read by the serving backend. An offline command,
``python -m ml_training.model_governance_report snapshot``, computes the status from them and writes a read-only snapshot.
This module reads only that snapshot file. It never writes, and it never enables, records, proposes, transitions,
promotes or rolls back anything. The research champion pointer never changes the serving registry. An input-drift status
is an input statistic, not accuracy.

A snapshot can be out of date. Every response therefore carries the snapshot's generation time, and a missing or
unreadable snapshot is reported as such, never filled in with defaults.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[3]
SNAPSHOT = PROJECT / "_derived" / "governance" / "status-snapshot.json"
SNAPSHOT_SCHEMA = "medtwin.governance-status-snapshot.v1"
REFRESH = "python -m ml_training.model_governance_report snapshot"
DRIFT_NOTICE = "Input drift is a statistic of model inputs, not accuracy; any status needs a human review."


def _snapshot(path: Path) -> tuple[str, dict | None]:
    if not path.is_file():
        return "NO_SNAPSHOT", None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "SNAPSHOT_UNREADABLE", None
    if not isinstance(value, dict) or value.get("schema") != SNAPSHOT_SCHEMA or not isinstance(value.get("models"), dict):
        return "SNAPSHOT_SCHEMA_UNKNOWN", None
    if value.get("read_only") is not True or value.get("automatic_actions") != "NONE":
        return "SNAPSHOT_REFUSED_NOT_READ_ONLY", None
    return "OK", value


def governance_status(model_id: str, *, snapshot_path: Path | None = None) -> dict[str, Any]:
    state, value = _snapshot(snapshot_path or SNAPSHOT)
    base: dict[str, Any] = {"model_id": model_id, "read_only": True, "automatic_actions": "NONE",
                            "snapshot": {"status": state, "refresh_command": REFRESH}}
    if value is None:
        return {**base, "lifecycle": None, "monitoring": None}
    base["snapshot"]["generated_utc"] = value.get("generated_utc")
    entry = value["models"].get(model_id)
    if isinstance(entry, dict):
        lifecycle, monitoring = entry.get("lifecycle"), entry.get("monitoring")
        base["snapshot"]["model_listed"] = True
    else:  # not in either store when the snapshot was made: store-wide policies and chains, nothing for this model
        store_wide = value.get("store_wide") or {}
        lifecycle = {**(store_wide.get("lifecycle") or {}), "candidates": [], "research_champion": None,
                     "rollback_target": None, "serving_registry_changed": False}
        monitoring = {**(store_wide.get("monitoring") or {}), "reference_versions": [], "drift_reports": 0,
                      "latest_drift": None, "notice": DRIFT_NOTICE}
        base["snapshot"]["model_listed"] = False
    return {**base, "lifecycle": lifecycle, "monitoring": monitoring}
