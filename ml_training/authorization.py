"""Operator training holds checked before model/device allocation."""
from pathlib import Path
import hashlib
import json
import os

PROTOCOL=Path(__file__).resolve().parents[1]/"docs/validation/protocols/kits19-tumour-replacement-v1.json"
# Owner-approved CPU-only variant (2026-11-19). It never lifts the GPU hold recorded in PROTOCOL.
CPU_PROTOCOL=PROTOCOL.with_name("kits19-tumour-replacement-cpu-v1.json")


def _evidence_matches(approval, root):
    if approval.get("status")!="APPROVED" or not approval.get("evidence_path") or not approval.get("sha256"):
        return False
    path=Path(approval["evidence_path"])
    if not path.is_absolute(): path=root/path
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==approval["sha256"]


def cpu_training_authorized():
    """True only with CUDA hidden from this process and a CPU-only protocol whose owner and rights evidence match."""
    if os.environ.get("CUDA_VISIBLE_DEVICES")!="-1":
        return False
    try: record=json.loads(CPU_PROTOCOL.read_text(encoding="utf-8"))
    except (OSError,ValueError): return False
    state=record.get("operational_authorization") or {}
    if record.get("state")!="CPU_TRAINING_APPROVED" or state.get("cpu_only") is not True or state.get("gpu_training_authorized") is not False:
        return False
    return all(_evidence_matches(state.get(field) or {}, CPU_PROTOCOL.parents[3]) for field in ("owner_approval","research_rights_decision"))


def require_training_authorization(model_id="", dataset_id=""):
    identity=f"{model_id} {dataset_id}".casefold()
    if not any(token in identity for token in ("kits19","kidney_tumour","kidney-tumour","kidney_tumor")):
        return
    if cpu_training_authorized():
        return
    try: record=json.loads(PROTOCOL.read_text(encoding="utf-8"))
    except (OSError,ValueError): raise PermissionError("KIDNEY_TRAINING_AUTHORIZATION_UNAVAILABLE") from None
    state=record.get("operational_authorization") or {}
    if record.get("state")!="TRAINING_APPROVED" or state.get("gpu_training_authorized") is not True:
        raise PermissionError("BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW")
    for field in ("rights_review","hardware_stability_review","owner_approval"):
        approval=state.get(field) or {}
        if approval.get("status")!="APPROVED" or not approval.get("evidence_path") or not approval.get("sha256"):
            raise PermissionError("BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW")
        path=Path(approval["evidence_path"])
        if not path.is_absolute(): path=PROTOCOL.parents[3]/path
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=approval["sha256"]:
            raise PermissionError("TRAINING_APPROVAL_EVIDENCE_MISMATCH")
