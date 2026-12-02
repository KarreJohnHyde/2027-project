"""Research analytics and manuscript traceability."""

from __future__ import annotations

from collections import Counter
import hashlib
import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.database import get_db
from app.models.entities import User
from app.services.analytics_service import research_overview
from app.services.auth import get_current_user

router = APIRouter(tags=["Research Analytics"])
TRACEABILITY_PATH = PROJECT_ROOT / "docs" / "research" / "traceability.json"
FUSION_PILOT_RESULT = PROJECT_ROOT / "artifacts" / "phase2-2026-11-20" / "padufes-fusion-pilot" / "result.json"
FUSION_PILOT_PROTOCOL = PROJECT_ROOT / "docs" / "validation" / "protocols" / "padufes-fusion-pilot-v1.json"


def _fusion_pilot_status() -> dict:
    if not FUSION_PILOT_RESULT.is_file():
        return {
            "status": "NOT_AVAILABLE",
            "protocol_verified": False,
            "reason": "artifacts/phase2-2026-11-20/padufes-fusion-pilot/result.json has not been generated.",
            "arms": {},
            "paired": {},
        }
    try:
        payload = json.loads(FUSION_PILOT_RESULT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "status": "NOT_AVAILABLE",
            "protocol_verified": False,
            "reason": f"Failed to parse fusion pilot result: {exc}",
            "arms": {},
            "paired": {},
        }
    protocol_sha = None
    if FUSION_PILOT_PROTOCOL.is_file():
        protocol_sha = hashlib.sha256(FUSION_PILOT_PROTOCOL.read_bytes()).hexdigest()
    recorded_sha = payload.get("protocol_sha256")
    protocol_verified = bool(protocol_sha and recorded_sha and protocol_sha == recorded_sha)
    status = "AVAILABLE" if protocol_verified else "PROTOCOL_MISMATCH"
    response = {
        **payload,
        "status": status,
        "protocol_verified": protocol_verified,
        "expected_protocol_sha256": protocol_sha,
        "result_path": "artifacts/phase2-2026-11-20/padufes-fusion-pilot/result.json",
        "protocol_path": "docs/validation/protocols/padufes-fusion-pilot-v1.json",
    }
    if not protocol_verified:
        response["reason"] = (
            "Protocol file is missing."
            if protocol_sha is None
            else "Recorded protocol_sha256 does not match docs/validation/protocols/padufes-fusion-pilot-v1.json."
        )
    return response


@router.get("/analytics/research")
def get_research_analytics(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Charts computed from real workspace artifacts, each with its provenance."""
    return research_overview(db, current_user)


@router.get("/research/traceability")
def get_traceability(current_user: User = Depends(get_current_user)):
    try:
        payload = json.loads(TRACEABILITY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"status": "NOT_AVAILABLE", "reason": "docs/research/traceability.json has not been generated.", "claims": []}
    payload["status_counts"] = dict(Counter(claim["status"] for claim in payload.get("claims", [])))
    return payload


@router.get("/research/fusion-pilot")
def get_fusion_pilot(current_user: User = Depends(get_current_user)):
    """Paired image + metadata 6-arm fusion pilot (META-02, PAD-UFES-20), integrity-verified against its protocol."""
    return _fusion_pilot_status()
