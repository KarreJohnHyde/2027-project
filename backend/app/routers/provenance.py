"""Case-scoped evidence provenance and audit-history endpoints."""

from typing import List

from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Literal
from sqlalchemy import String, and_, cast, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import AuditEvent, Examination, Finding, UploadedFile, User, MedicalMeasurement, ClinicalReportStatement
from app.schemas.entities import AuditEventResponse
from app.services.auth import get_current_user, verify_case_access


router = APIRouter(tags=["Evidence Provenance"])


@router.get("/cases/{case_id}/evidence/{kind}/{item_id}")
def inspect_evidence(case_id: int, kind: Literal["measurement", "statement"], item_id: int,
                     db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.services.effective_evidence import correction_index, effective_record, MEASUREMENT_FIELDS, STATEMENT_FIELDS
    verify_case_access(case_id, current_user, db, access="read")
    item: MedicalMeasurement | ClinicalReportStatement | None
    if kind == "measurement":
        item = db.query(MedicalMeasurement).filter(MedicalMeasurement.id == item_id, MedicalMeasurement.case_id == case_id).first()
    else:
        item = db.query(ClinicalReportStatement).filter(ClinicalReportStatement.id == item_id,
                                                        ClinicalReportStatement.case_id == case_id).first()
    if item is None: raise HTTPException(404, detail="EVIDENCE_NOT_IN_CASE")
    finding = item.finding
    # A measurement records its source file; a report statement's source is the file its finding's run read.
    source_id = item.source_file_id if isinstance(item, MedicalMeasurement) else finding.inference_run.file_id if finding.inference_run else None
    source = db.get(UploadedFile, source_id) if source_id else None
    if source is not None and source.case_id != case_id: raise HTTPException(409, detail="SOURCE_BINDING_INVALID")
    fields = MEASUREMENT_FIELDS if kind == "measurement" else STATEMENT_FIELDS
    original = {key: getattr(item, key, None) for key in fields.values()}
    original.update({"source_span": item.source_span, "extractor_version": item.extractor_version})
    measurements, statements = correction_index(db, case_id)
    entries = (measurements if kind == "measurement" else statements).get(item.id, [])
    view = effective_record(original, entries, fields)
    active = bool(source and source.is_associated and not source.withdrawn_at and not source.superseded_by_file_id)
    return {"schema_version": "medtwin.evidence-inspector.v1", "case_id": case_id, "kind": kind, "item_id": item.id,
            "finding_id": finding.id, "original": original, "reviewed_view": view,
            "review_status": finding.review_status.value, "extraction_method": getattr(item, "extraction_method", None) or "TRANSPARENT_RULE_BASELINE",
            "source": {"upload_id": source_id, "available": source is not None, "active": active,
                       "filename": source.filename if source else None, "sha256": source.file_hash if source else None,
                       "binding_level": "PERSISTED_UPLOAD_SHA256", "page": item.source_page,
                       "bbox": getattr(item, "source_bbox", None), "coordinate_space": getattr(item, "source_bbox_coordinate_space", None),
                       "span_start": item.source_span_start, "span_end": item.source_span_end},
            "corrections": entries, "clinical_accuracy_verified": False}


def audit_details_case_id_expr(dialect_name: str):
    """Index-matched SQL expression extracting AuditEvent.details['case_id'] as text."""
    if dialect_name == "postgresql":
        return AuditEvent.details.op("->>")(literal_column("'case_id'"))
    if dialect_name == "sqlite":
        return cast(func.json_extract(AuditEvent.details, literal_column("'$.case_id'")), String)
    return AuditEvent.details["case_id"].as_string()


@router.get("/cases/{case_id}/provenance", response_model=List[AuditEventResponse])
def get_case_provenance(
    case_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return persisted metadata-only audit events authorized for one case."""
    verify_case_access(case_id, current_user, db, access="read")

    resource_ids = {
        "CASE": {str(case_id)},
        "EXAMINATION": {
            str(row.id) for row in db.query(Examination.id).filter(Examination.case_id == case_id).all()
        },
        "FILE": {
            str(row.id) for row in db.query(UploadedFile.id).filter(UploadedFile.case_id == case_id).all()
        },
        "FINDING": {
            str(row.id) for row in db.query(Finding.id).filter(Finding.case_id == case_id).all()
        },
    }

    predicates = [
        and_(AuditEvent.resource_type == resource_type, AuditEvent.resource_id.in_(sorted(ids)))
        for resource_type, ids in resource_ids.items()
        if ids
    ]
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    case_id_expr = audit_details_case_id_expr(dialect_name)
    predicates.append(
        and_(
            case_id_expr == str(case_id),
            or_(
                AuditEvent.resource_type != "CASE",
                AuditEvent.resource_id == str(case_id),
            ),
        )
    )
    stmt = (
        select(AuditEvent)
        .where(or_(*predicates))
        .order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc())
        .limit(limit)
    )
    return list(db.scalars(stmt).all())
