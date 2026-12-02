"""Experimental BiomedBERT Phase 1 candidates: read-only status and an opt-in span extraction endpoint.

Research only and not validated. Nothing here replaces scispaCy, medSpaCy or the rule extractor, writes to a case, or
changes a report label. Extraction is off unless MEDTWIN_BIOMEDBERT_EXPERIMENTAL=on, and it is limited to verified
researcher (or administrator) accounts. The submitted text is processed in memory and is not stored or logged.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.models.entities import User, UserRole
from app.services import biomedbert_experimental as experimental
from app.services.auth import get_current_user, require_role

router = APIRouter(prefix="/research/biomedbert", tags=["Experimental BiomedBERT (research only)"])
researcher = require_role(UserRole.RESEARCHER)

REFUSAL_STATUS = {
    "DISABLED": status.HTTP_503_SERVICE_UNAVAILABLE,
    "MEMORY_BELOW_FLOOR": status.HTTP_503_SERVICE_UNAVAILABLE,
    "UNKNOWN_TASK": status.HTTP_404_NOT_FOUND,
    "TEXT_LENGTH": 422,
    "TASK_NOT_SERVED": status.HTTP_409_CONFLICT,
}


class ExtractRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=experimental.MAX_CHARACTERS)


@router.get("/status")
def read_status(_: User = Depends(get_current_user)):
    return experimental.status()


@router.post("/{task}/extract")
def extract(task: str, request: ExtractRequest, _: User = Depends(researcher)):
    try:
        return experimental.extract(task, request.text)
    except experimental.ExperimentalUnavailable as refused:
        # Integrity refusals (changed head, protocol or encoder files) are conflicts with the frozen record.
        raise HTTPException(status_code=REFUSAL_STATUS.get(refused.code, status.HTTP_409_CONFLICT),
                            detail={"code": refused.code, "detail": str(refused)}) from refused
