"""META-09 governance status, computed offline from the lifecycle and monitoring file stores.

The serving backend must never import or read those stores; ``scripts/tests/test_model_monitoring.py`` checks the import
half of that rule. This module therefore computes the status here, from the stores, and writes a read-only snapshot. The
backend's status endpoint reads only that snapshot.

Nothing here enables monitoring, records drift, proposes, transitions, promotes or rolls back a candidate. A store that
does not exist reads as empty, with its default (disabled) policy, and nothing is created in it. A policy asking for
automatic promotion, raw-input storage or influence on serving is reported as POLICY_REFUSED. An input-drift status is a
statistic of model inputs, not accuracy.

    python -m ml_training.model_governance_report snapshot [--model-id ID ...] [--out PATH]
"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ml_training import model_lifecycle as lifecycle
from ml_training import model_monitoring as monitoring

SNAPSHOT_SCHEMA = "medtwin.governance-status-snapshot.v1"
DEFAULT_SNAPSHOT = lifecycle.ROOT / "_derived" / "governance" / "status-snapshot.json"
DRIFT_NOTICE = "Input drift is a statistic of model inputs, not accuracy; any status needs a human review."


def _json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _safe_id(model_id: str) -> bool:
    return bool(model_id) and all(c.isalnum() or c in "-_." for c in model_id)


def governance_status(model_id: str, *, lifecycle_dir: Path | None = None,
                      monitoring_dir: Path | None = None) -> dict[str, Any]:
    """Read-only status for one model: candidates, research champion, rollback target and input drift."""
    life = lifecycle.LifecycleStore(lifecycle_dir or lifecycle.DEFAULT_STORE)
    watch = monitoring.MonitoringStore(monitoring_dir or monitoring.DEFAULT_STORE)
    try:
        life_policy = {"status": "OK", **life.policy()}
    except lifecycle.LifecycleRefused as refused:
        life_policy = {"status": "POLICY_REFUSED", "reason": refused.code}
    candidates: list[dict[str, Any]] = []
    folder = life.directory / "candidates"
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = _json(path)
        if record is None:
            candidates.append({"candidate_id": path.stem, "state": "UNREADABLE"})
        elif record.get("model_id") == model_id:
            candidates.append({key: record.get(key) for key in ("candidate_id", "state", "version", "base_checkpoint_sha256",
                                                                 "frozen_test_used", "research_only")})
    champion = life.champion(model_id) if _safe_id(model_id) else None
    try:
        watch_policy = {"status": "OK", **watch.policy()}
    except monitoring.MonitoringRefused as refused:
        watch_policy = {"status": "POLICY_REFUSED", "reason": refused.code}
    drift_folder: Path | None
    try:
        references = watch.reference_versions(model_id)
        drift_folder = watch.directory / "drift" / model_id
    except monitoring.MonitoringRefused as refused:
        references, drift_folder = [], None
        watch_policy = {**watch_policy, "model_id_refused": refused.code}
    drift = sorted(drift_folder.glob("*.json")) if drift_folder is not None and drift_folder.is_dir() else []
    latest = _json(drift[-1]) if drift else None
    return {
        "model_id": model_id,
        "read_only": True,
        "automatic_actions": "NONE",
        "lifecycle": {
            "policy": life_policy, "candidates": candidates, "events": len(life.events()), "chain_intact": life.verify_chain(),
            "research_champion": ({key: champion.get(key) for key in ("candidate_id", "checkpoint_sha256", "set_utc")}
                                  if champion else None),
            "rollback_target": ((champion.get("previous") or {}).get("candidate_id") if champion else None),
            "serving_registry_changed": False,
        },
        "monitoring": {
            "policy": watch_policy, "reference_versions": references, "drift_reports": len(drift),
            "latest_drift": ({key: latest.get(key) for key in ("status", "reasons", "registered_utc", "reference_version")}
                             if latest else None),
            "events": len(watch.events()), "chain_intact": watch.verify_chain(),
            "notice": DRIFT_NOTICE,
        },
    }


def known_model_ids(lifecycle_dir: Path, monitoring_dir: Path) -> list[str]:
    """Every model id that appears in either store (candidates, champions, references, drift)."""
    found: set[str] = set()
    for path in sorted((lifecycle_dir / "candidates").glob("*.json")) if (lifecycle_dir / "candidates").is_dir() else []:
        record = _json(path)
        if record and isinstance(record.get("model_id"), str):
            found.add(record["model_id"])
    if (lifecycle_dir / "champions").is_dir():
        found.update(path.stem for path in (lifecycle_dir / "champions").glob("*.json"))
    for sub in ("references", "drift"):
        if (monitoring_dir / sub).is_dir():
            found.update(path.name for path in (monitoring_dir / sub).iterdir() if path.is_dir())
    return sorted(model_id for model_id in found if _safe_id(model_id))


def snapshot(model_ids: list[str] | None = None, *, lifecycle_dir: Path | None = None,
             monitoring_dir: Path | None = None) -> dict[str, Any]:
    life_dir = lifecycle_dir or lifecycle.DEFAULT_STORE
    watch_dir = monitoring_dir or monitoring.DEFAULT_STORE
    ids = sorted(set(model_ids or []) | set(known_model_ids(life_dir, watch_dir)))
    models = {model_id: governance_status(model_id, lifecycle_dir=life_dir, monitoring_dir=watch_dir) for model_id in ids}
    # Store-wide facts, so a model absent from the stores still gets its policies and chain state.
    empty = governance_status("__no_model__", lifecycle_dir=life_dir, monitoring_dir=watch_dir)
    return {
        "schema": SNAPSHOT_SCHEMA,
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "read_only": True,
        "automatic_actions": "NONE",
        "store_wide": {
            "lifecycle": {key: empty["lifecycle"][key] for key in ("policy", "events", "chain_intact")},
            "monitoring": {key: empty["monitoring"][key] for key in ("policy", "events", "chain_intact")},
        },
        "models": models,
    }


def write_snapshot(out: Path = DEFAULT_SNAPSHOT, model_ids: list[str] | None = None, *, lifecycle_dir: Path | None = None,
                   monitoring_dir: Path | None = None) -> dict[str, Any]:
    from ml_training.durable_checkpoint import write_json_durably

    if lifecycle.SERVING_REGISTRY_DIR.resolve() in (out.resolve(), *out.resolve().parents):
        raise ValueError("SNAPSHOT_INSIDE_SERVING_REGISTRY")
    value = snapshot(model_ids, lifecycle_dir=lifecycle_dir, monitoring_dir=monitoring_dir)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json_durably(out, value)
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("snapshot", help="write the read-only status snapshot that the backend serves")
    make.add_argument("--model-id", action="append", default=[])
    make.add_argument("--out", type=Path, default=DEFAULT_SNAPSHOT)
    args = parser.parse_args(argv)
    value = write_snapshot(args.out, args.model_id)
    print(json.dumps({"out": str(args.out), "models": sorted(value["models"]), "generated_utc": value["generated_utc"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
