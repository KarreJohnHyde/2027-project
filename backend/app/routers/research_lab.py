"""Case-bound research workflows. No clinical inference or remote execution side effects."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
import time

from app.database import get_db, is_unique_violation
from app.models.entities import (User, UserRole, UploadedFile, MedicalMeasurement, HumanReview, Finding, AuditEvent, QueuedJob)
from app.models.research_lab import ResearchDecision, ResearchReservation
from app.schemas.research_lab import WorkRequest, ImpactRequest, DecisionRequest, EvidenceSnapshot
from app.services.auth import get_current_user, require_role, verify_case_access
from app.services import research_lab_core as core, research_lab_analysis as analysis, research_lab_experiments as experiments

router = APIRouter(prefix="/cases/{case_id}/research-lab", tags=["Research Lab"])
professional = require_role(UserRole.RESEARCHER, UserRole.CLINICIAN)


@router.get("/evidence-version")
def version(case_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    verify_case_access(case_id, user, db, access="read")
    return core.evidence_version(db, case_id)


@router.post("/export-registrations", status_code=201)
def register_export(case_id: int, request: EvidenceSnapshot, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    verify_case_access(case_id, user, db)
    if request.purpose != "report_export" or request.content_sha256 is None or request.expected_source_versions is None or request.parent_ids:
        core.fail("HASH_BOUND_REPORT_EXPORT_REQUIRED")
    # Export fingerprints include inactive evidence retained for audit. It cannot be
    # submitted as an active research input, so use a dedicated export receipt.
    versions = core.evidence_version(db, case_id)
    if request.expected_source_versions != versions["source_versions"] or set(request.source_ids) != {int(k) for k in versions["source_versions"]}:
        core.fail("EVIDENCE_CHANGED_DURING_EXPORT", 409)
    from app.models.research_lab import ResearchArtifact
    row = ResearchArtifact(case_id=case_id, kind="evidence_snapshot", title=request.title, created_by_id=user.id,
                           payload=request.model_dump(), result={"state": "REPORT_EXPORT_REGISTERED", "content_sha256": request.content_sha256,
                           "evidence_version": versions["sha256"], "clinical_activation": False}, source_versions=versions["source_versions"],
                           parent_ids=[], digest=core.digest({"content_sha256": request.content_sha256, "evidence_version": versions["sha256"]}))
    if len(core.records(db, case_id)) >= core.MAX_RECORDS:
        core.fail("RESEARCH_RECORD_LIMIT_REACHED", 413)
    db.add(row); db.commit(); db.refresh(row)
    return core.public_record(db, row)


@router.get("")
def workspace(case_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    verify_case_access(case_id, user, db, access="read")
    sources = db.query(UploadedFile).filter_by(case_id=case_id).order_by(UploadedFile.id).limit(core.MAX_SOURCES + 1).all()
    measurements = db.query(MedicalMeasurement).filter_by(case_id=case_id).order_by(MedicalMeasurement.id).limit(501).all()
    reviews = db.query(HumanReview).join(Finding).filter(Finding.case_id == case_id, HumanReview.correction_payload.isnot(None)).order_by(HumanReview.id).limit(201).all()
    graph = analysis.graph_for(db, case_id)
    cache = {}
    versions = core.source_versions(db, case_id)
    cache["_versions"] = versions
    for upload in sources[:core.MAX_SOURCES]:
        cache[upload.id] = (versions[str(upload.id)], bool(upload.is_associated and not upload.withdrawn_at and not upload.superseded_by_file_id))
    all_records = core.records(db, case_id)
    dashboards = analysis.study_summaries(db, case_id, all_records, cache)
    return {"schema_version": "medtwin.research-lab.v1", "case_id": case_id, **dashboards,
            "jobs": [{"id": j.id, "status": j.status, "progress": j.progress} for j in db.query(QueuedJob).filter_by(case_id=case_id, kind="RESEARCH_SHADOW_PREDICTION").order_by(QueuedJob.id.desc()).limit(30)],
            "sources": [{"id": s.id, "filename": s.filename, "modality": s.modality.value, "active": bool(s.is_associated and not s.withdrawn_at and not s.superseded_by_file_id),
                         "sha256": s.file_hash} for s in sources[:core.MAX_SOURCES]],
            "measurements": [{"id": m.id, "name": m.name, "display_name": m.display_name, "value": m.value, "unit": m.unit,
                              "date": m.documented_date, "source_id": m.source_file_id} for m in measurements[:500]],
            "corrections": [{"id": r.id, "finding_id": r.finding_id, "decision": r.decision.decision if r.decision else None} for r in reviews[:200]],
            "nodes": [n for n in graph["nodes"] if n["kind"] in {"measurement", "statement", "finding"}],
            "conflicts": graph["conflicts"], "learning_queue": analysis.learning_queue(db, case_id),
            "records": [core.public_record(db, r, cache) for r in reversed(all_records)],
            "truncated": len(sources) > core.MAX_SOURCES or len(measurements) > 500 or len(reviews) > 200,
            "clinical_activation": False}


@router.post("/impact-preview")
def impact(case_id: int, request: ImpactRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    verify_case_access(case_id, user, db, access="read")
    return core.impact_preview(db, case_id, request)


@router.post("/records", status_code=201)
def create(case_id: int, request: WorkRequest, db: Session = Depends(get_db), user: User = Depends(professional)):
    verify_case_access(case_id, user, db)
    if len(core.canonical(request.model_dump())) > 512*1024:
        core.fail("RESEARCH_RECORD_PAYLOAD_LIMIT_EXCEEDED", 413)
    if request.kind == "shadow_prediction":
        from fastapi.responses import JSONResponse
        from app.services import research_lab_jobs, job_queue
        study, upload, _ = research_lab_jobs.checked_study(db, case_id, request)
        identity = f"shadow:{case_id}:{study.id}:{core.digest(request.subject)}"
        payload = {"request": request.model_dump(), "source_version": core.source_version(db, case_id, upload.id)}
        existing = db.query(QueuedJob).filter_by(idempotency_key=identity).first()
        if existing and existing.payload != payload:
            core.fail("SHADOW_SUBJECT_ALREADY_BOUND_TO_ANOTHER_REQUEST", 409)
        job, _ = job_queue.enqueue(db, "RESEARCH_SHADOW_PREDICTION", case_id=case_id, file_id=upload.id, resource="GPU",
            requested_by=user, payload=payload, idempotency_key=identity)
        reference=job_queue.job_reference(job)
        if job.payload != payload:
            core.fail("SHADOW_SUBJECT_ALREADY_BOUND_TO_ANOTHER_REQUEST", 409)
        if job_queue.execution_mode() == "inline" and job.status == "QUEUED":
            claimed = job_queue.claim_execution(db, f"shadow-inline:{job_queue.default_worker_id()}",job_id=reference.job_id,expected_job=reference)
            if claimed:
                job = job_queue.run_claimed(db,claimed.job,claimed.identity.lease_owner,execution_claim=claimed.identity)
            else:
                job=job_queue.refresh_job(db,reference)
        return JSONResponse(status_code=202, content={"queued_job": job_queue.serialize(job), "clinical_workflow_influence": False})
    # SQLCipher can report a stale WAL read snapshot as primary SQLITE_BUSY (5),
    # losing SQLite's extended BUSY_SNAPSHOT (517). Roll back and rebuild this
    # local metadata transaction once; never retry a commit, model job or an
    # arbitrary operational failure. All source/parent/access checks run again.
    user_id = user.id
    started = time.monotonic()
    for attempt in range(2):
        body_complete = False
        try:
            if db.get_bind().dialect.name == "sqlite":
                connection = db.connection()
                # Legacy SQLite drivers don't BEGIN for SELECT. Without a real
                # outer transaction, RELEASE of the first SAVEPOINT commits
                # before db.commit(), defeating both rollback and retry rules.
                if not connection.connection.driver_connection.in_transaction:
                    connection.exec_driver_sql("BEGIN")
            with db.begin_nested():
                user = db.get(User, user_id, populate_existing=True)
                if user is None or not user.is_active:
                    raise HTTPException(403, detail="ACTIVE_RESEARCH_REQUESTER_REQUIRED")
                professional(user)
                verify_case_access(case_id, user, db)
                result = _create_work(db, case_id, user_id, request)
                body_complete = True
        except IntegrityError as exc:
            matched = is_unique_violation(
                exc,
                constraint_names={"uq_research_lab_reservation"},
                sqlite_columns=(
                    "research_lab_reservations.case_id",
                    "research_lab_reservations.scope",
                    "research_lab_reservations.token",
                ),
            )
            if matched is False:
                raise
            if matched is True or "UNIQUE" in str(getattr(exc, "orig", exc)).upper():
                raise HTTPException(409, detail="RESEARCH_REPLAY_OR_CONCURRENT_DUPLICATE") from exc
            raise
        except OperationalError as exc:
            busy = db.get_bind().dialect.name == "sqlite" and getattr(exc.orig, "sqlite_errorcode", None) in {5, 517}
            if not busy or body_complete:
                raise
            db.rollback()  # discard reservations, partial artifacts and the stale snapshot together
            if attempt or time.monotonic()-started >= 2:
                raise HTTPException(503, detail="RESEARCH_STORAGE_BUSY_RETRY", headers={"Retry-After":"1"}) from None
            continue
        db.commit()  # outcome may be uncertain if this fails: NEVER replay it
        return result


def _create_work(db, case_id, user_id, request):
    kind = request.kind
    from app.services import research_lab_operations as operations
    if kind in operations.KINDS:
        try:
            result, sources, parents = getattr(operations, kind)(db, case_id, db.get(User, user_id), request)
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            if kind == "hospital_sandbox":
                core.fail("INVALID_SUPPORTED_SANDBOX_MESSAGE_STRUCTURE")
            raise
    elif kind == "evidence_snapshot":
        result, sources, parents = {"state": "EVIDENCE_VERSION_REGISTERED", "purpose": request.purpose,
            "content_sha256": request.content_sha256, "export_bytes_verified": False}, request.source_ids, []
    elif kind == "trial_protocol":
        result, sources, parents = {"state": "FROZEN_TARGET_TRIAL_PROTOCOL", "causal_identification_established": False}, [], []
    elif kind in {"experiment_protocol", "experiment_run", "network_protocol", "network_result"}:
        result, sources, parents = getattr(experiments, kind)(db, case_id, request)
    else:
        result, sources, parents = getattr(analysis, kind)(db, case_id, request)
    if kind == "learning_label":
        token = core.digest("case_partition")
        lock = db.query(ResearchReservation).filter_by(case_id=case_id, scope="learning_partition", token=token).first()
        if lock and lock.value != request.partition:
            core.fail("SUBJECT_PARTITION_ALREADY_LOCKED", 409)
        if not lock:
            experiments.reserve(db, case_id, "learning_partition", "case_partition", request.partition)
    if kind == "learning_dataset":
        experiments.reserve(db, case_id, "learning_dataset_version", request.version)
    if kind == "shadow_batch":
        for row in request.rows:
            experiments.reserve(db, case_id, f"shadow:{request.study_id}", row.subject)
    if kind == "shadow_outcomes":
        batch = core.artifact(db, case_id, request.batch_id)
        if batch.created_by_id == user_id:
            core.fail("INDEPENDENT_OUTCOME_REVIEWER_REQUIRED", 403)
        for row in request.rows:
            experiments.reserve(db, case_id, f"shadow_outcome:{batch.payload['study_id']}", row.subject)
    return core.save(db, case_id, user_id, request, result, sources, parents)


@router.post("/records/{artifact_id}/decision", status_code=201)
def decide(case_id: int, artifact_id: str, request: DecisionRequest, db: Session = Depends(get_db), user: User = Depends(professional)):
    verify_case_access(case_id, user, db)
    row = core.artifact(db, case_id, artifact_id)
    core.require_fresh(db, row)
    if row.created_by_id == user.id:
        core.fail("INDEPENDENT_RESEARCH_REVIEWER_REQUIRED", 403)
    if db.query(ResearchDecision).filter_by(artifact_id=artifact_id).first():
        core.fail("RESEARCH_RECORD_ALREADY_DECIDED", 409)
    try:
        db.add(ResearchDecision(artifact_id=artifact_id, decided_by_id=user.id, decision=request.decision, rationale=request.rationale))
        db.add(AuditEvent(user_id=user.id, action="RESEARCH_RECORD_REVIEWED", resource_type="CASE", resource_id=str(case_id),
                          details={"case_id": case_id, "artifact_id": artifact_id, "decision": request.decision}))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        matched = is_unique_violation(
            exc,
            constraint_names={"uq_research_lab_decision"},
            sqlite_columns=("research_lab_decisions.artifact_id",),
        )
        if matched is False:
            raise
        if (
            matched is True
            or db.query(ResearchDecision).filter_by(artifact_id=artifact_id).first() is not None
        ):
            raise HTTPException(409, detail="RESEARCH_RECORD_ALREADY_DECIDED") from exc
        raise
    return core.public_record(db, row)


@router.get("/records/{artifact_id}")
def get_record(case_id: int, artifact_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    verify_case_access(case_id, user, db, access="read")
    return core.public_record(db, core.artifact(db, case_id, artifact_id))


@router.get("/networks/{network_id}/package")
def package(case_id: int, network_id: str, db: Session = Depends(get_db), user: User = Depends(professional)):
    verify_case_access(case_id, user, db)
    return experiments.evaluation_package(db, case_id, network_id)


@router.get("/annotation-sources/{source_id}/image")
def annotation_image(case_id: int, source_id: int, view: str = "raster", page: int = 1, axis: str = "axial", slice_index: int = 0,
                     db: Session = Depends(get_db), user: User = Depends(professional)):
    import json
    from fastapi.responses import Response
    from app.services.research_lab_operations import source_image
    verify_case_access(case_id, user, db, access="read")
    if not 1 <= page <= 250 or not 0 <= slice_index <= 100000 or axis not in {"axial","coronal","sagittal"}:
        core.fail("INVALID_ANNOTATION_FRAME")
    content, info = source_image(db, case_id, user, source_id, view, page, axis, slice_index)
    return Response(content, media_type="image/png", headers={"X-MedTwin-Annotation": json.dumps(info), "Cache-Control": "private, no-store"})


@router.get("/packages/{artifact_id}/download")
def download_package(case_id: int, artifact_id: str, db: Session = Depends(get_db), user: User = Depends(professional)):
    from fastapi.responses import Response
    from app.services.research_lab_operations import package_download
    verify_case_access(case_id, user, db, access="read")
    return Response(package_download(db, case_id, artifact_id), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="research-evidence-{artifact_id}.zip"',"Cache-Control":"private, no-store"})
