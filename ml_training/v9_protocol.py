"""Bind a training run to its registered V9 protocol (docs/validation/protocols/*-v9.json).

A V9 protocol names its model, task, candidate architectures and, for some, input sizes. Training under one needs the
owner's run approval recorded in the protocol itself (state RUNS_APPROVED with runs_approved true); a prepare-only check
may run before that. The run records the protocol's path and SHA-256 so a later edit to the protocol is visible.
"""
from __future__ import annotations

import json
from pathlib import Path

from ml_training.common import sha256_file

SCHEMA = "medtwin.v9-training-protocol.v1"
RUNS_APPROVED = "RUNS_APPROVED"


def bind_by_manifest(path: Path, *, manifest_sha256: str, candidate_names: dict[str, tuple[str, ...]], architecture: str,
                     training: bool) -> dict:
    """For trainers that know their manifest but not a model id (the volumetric trainers): the protocol must pin this exact
    manifest, and the architecture must map to one of the protocol's named candidates."""
    protocol = json.loads(Path(path).read_text(encoding="utf-8"))
    if protocol.get("schema_version") != SCHEMA: raise ValueError("V9_PROTOCOL_SCHEMA_REQUIRED")
    if protocol.get("data", {}).get("manifest_sha256") != manifest_sha256: raise ValueError("PROTOCOL_MANIFEST_MISMATCH")
    allowed = set(protocol.get("training", {}).get("candidates", []))
    matched = [name for name in candidate_names.get(architecture, ()) if name in allowed]
    if not matched: raise ValueError("PROTOCOL_CANDIDATE_MISMATCH:" + architecture)
    if training and (protocol.get("state") != RUNS_APPROVED or protocol.get("runs_approved") is not True):
        raise PermissionError(f"PROTOCOL_RUNS_NOT_APPROVED: state is {protocol.get('state')!r}; use --prepare-only to check the setup")
    return {"protocol_id": protocol.get("protocol_id"), "state": protocol.get("state"), "candidate": matched[0],
            "path": str(path), "sha256": sha256_file(Path(path))}


def bind(path: Path, *, model_id: str, task_id: str, candidates: list[str], training: bool,
         input_size: int | None = None) -> dict:
    protocol = json.loads(Path(path).read_text(encoding="utf-8"))
    if protocol.get("schema_version") != SCHEMA: raise ValueError("V9_PROTOCOL_SCHEMA_REQUIRED")
    if protocol.get("model_id") != model_id or protocol.get("task_id") != task_id: raise ValueError("PROTOCOL_TASK_OR_MODEL_MISMATCH")
    allowed = protocol.get("training", {}).get("candidates", [])
    if not candidates or any(name not in allowed for name in candidates):
        raise ValueError("PROTOCOL_CANDIDATE_MISMATCH:" + ",".join(name for name in candidates if name not in allowed))
    sizes = protocol.get("training", {}).get("input_resolution_px")
    if input_size is not None and sizes and input_size not in sizes: raise ValueError("PROTOCOL_INPUT_SIZE_MISMATCH")
    if training and (protocol.get("state") != RUNS_APPROVED or protocol.get("runs_approved") is not True):
        raise PermissionError(f"PROTOCOL_RUNS_NOT_APPROVED: state is {protocol.get('state')!r}; use --prepare-only to check the setup")
    return {"protocol_id": protocol.get("protocol_id"), "state": protocol.get("state"), "path": str(path), "sha256": sha256_file(Path(path))}
