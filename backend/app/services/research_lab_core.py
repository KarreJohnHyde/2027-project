"""Case authorization is enforced by the router; every referenced row is rebound here."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy.orm import Session, selectinload

from app.models.entities import (UploadedFile, Finding, InferenceRun, MedicalMeasurement, ClinicalReportStatement,
                                HumanReview, AuditEvent, Examination, ReviewedDemographics, DocumentedAttribute, Case,
                                ForecastRecord, PrognosisEvaluation, ConcordanceRecord)
from app.models.research_lab import ResearchArtifact, ResearchDecision
from app.services.effective_evidence import correction_index, effective_record, MEASUREMENT_FIELDS
from app.services.evidence_synthesis import eligible_upload

MAX_SOURCES = 200
MAX_RECORDS = 500


def fail(code, status=422):
    raise HTTPException(status, detail=code)


def canonical(value):
    def encode(item):
        if isinstance(item, datetime):
            return item.isoformat()
        if isinstance(item, Enum):
            return item.value
        raise TypeError(type(item).__name__)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, default=encode).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def case_row(db, model, item_id, case_id):
    row = db.get(model, item_id)
    if row is None or row.case_id != case_id:
        fail("RESEARCH_REFERENCE_NOT_IN_CASE", 404)
    return row


def source(db, case_id, source_id, *, active=True):
    row = case_row(db, UploadedFile, source_id, case_id)
    if active and not eligible_upload(row, case_id):
        fail("RESEARCH_SOURCE_INACTIVE", 409)
    return row


def finding_source(db, case_id, finding_id):
    finding = case_row(db, Finding, finding_id, case_id)
    run = finding.inference_run
    if run is None or run.case_id != case_id:
        fail("FINDING_SOURCE_BINDING_REQUIRED")
    return finding, source(db, case_id, run.file_id)


def source_version(db, case_id, source_id):
    """Source metadata fingerprint, including reviews and conservative case context.

    This binds registered source hashes; it is not an on-disk byte integrity scan.
    """
    versions = source_versions(db, case_id)
    if str(source_id) not in versions:
        fail("RESEARCH_REFERENCE_NOT_IN_CASE", 404)
    return versions[str(source_id)]


def source_versions(db, case_id):
    """Bulk bounded reads avoid a source-by-source query fanout in report export."""
    def rows(model):
        result = db.query(model).filter_by(case_id=case_id).order_by(model.id).limit(10001).all()
        if len(result) > 10000:
            fail("SOURCE_DEPENDENCY_LIMIT_EXCEEDED", 413)
        return result
    uploads = rows(UploadedFile)
    if len(uploads) > MAX_SOURCES:
        fail("EVIDENCE_VERSION_SOURCE_LIMIT_EXCEEDED", 413)
    runs, findings, measurements, statements = rows(InferenceRun), rows(Finding), rows(MedicalMeasurement), rows(ClinicalReportStatement)
    reviews = db.query(HumanReview).join(Finding).filter(Finding.case_id == case_id).options(selectinload(HumanReview.decision)).order_by(HumanReview.id).limit(10001).all()
    if len(reviews) > 10000:
        fail("SOURCE_DEPENDENCY_LIMIT_EXCEEDED", 413)
    context = [db.get(Case, case_id)]
    for model in [Examination, ReviewedDemographics, DocumentedAttribute, ForecastRecord, PrognosisEvaluation, ConcordanceRecord]:
        context.extend(rows(model))
    def encode(row):
        return {"table": row.__tablename__, "values": {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name not in {"file_path", "filename", "stored_filename"}}}
    context_digest = digest([encode(row) for row in context])
    result = {}
    for upload in uploads:
        source_runs = [r for r in runs if r.file_id == upload.id]
        run_ids = {r.id for r in source_runs}
        source_findings = [f for f in findings if f.inference_run_id in run_ids]
        finding_ids = {f.id for f in source_findings}
        source_reviews = [r for r in reviews if r.finding_id in finding_ids]
        source_rows = [upload, *source_runs, *source_findings, *[m for m in measurements if m.source_file_id == upload.id],
                       *[s for s in statements if s.finding_id in finding_ids], *source_reviews, *[r.decision for r in source_reviews if r.decision]]
        result[str(upload.id)] = digest({"context": context_digest, "rows": [encode(r) for r in source_rows]})
    return result


def artifact(db, case_id, artifact_id, kind=None):
    row = case_row(db, ResearchArtifact, artifact_id, case_id)
    if kind and row.kind != kind:
        fail("RESEARCH_PARENT_KIND_MISMATCH")
    return row


def records(db, case_id):
    rows = db.query(ResearchArtifact).filter(ResearchArtifact.case_id == case_id).order_by(ResearchArtifact.created_at, ResearchArtifact.id).limit(MAX_RECORDS + 1).all()
    if len(rows) > MAX_RECORDS:
        fail("RESEARCH_RECORD_LIMIT_REACHED", 413)
    return rows


def stale_reasons(db, row, cache=None, seen=None):
    cache = {} if cache is None else cache
    seen = set() if seen is None else seen
    if row.id in seen:
        return ["DEPENDENCY_CYCLE"]
    seen = seen | {row.id}
    reasons = []
    if "_versions" not in cache:
        cache["_versions"] = source_versions(db, row.case_id)
    for key, expected in row.source_versions.items():
        sid = int(key)
        if sid not in cache:
            try:
                current = source(db, row.case_id, sid, active=False)
                cache[sid] = (cache["_versions"].get(str(sid)), eligible_upload(current, row.case_id))
            except HTTPException:
                cache[sid] = (None, False)
        actual, active = cache[sid]
        if actual != expected or (not active and row.kind != "evidence_snapshot"):
            reasons.append(f"SOURCE_CHANGED:{sid}")
    for pid in row.parent_ids:
        parent = db.get(ResearchArtifact, pid)
        if parent is None or parent.case_id != row.case_id or stale_reasons(db, parent, cache, seen):
            reasons.append(f"PARENT_CHANGED:{pid}")
        decision = db.query(ResearchDecision).filter_by(artifact_id=pid).first()
        if decision and decision.decision == "REJECTED":
            reasons.append(f"PARENT_REJECTED:{pid}")
    return reasons


def require_fresh(db, row):
    if stale_reasons(db, row):
        fail("STALE_RESEARCH_INPUT_REQUIRES_NEW_VERSION", 409)
    decision = db.query(ResearchDecision).filter_by(artifact_id=row.id).first()
    if decision and decision.decision == "REJECTED":
        fail("REJECTED_RESEARCH_INPUT", 409)


def public_record(db, row, cache=None):
    decision = db.query(ResearchDecision).filter_by(artifact_id=row.id).first()
    stale = stale_reasons(db, row, cache)
    return {"id": row.id, "kind": row.kind, "title": row.title, "created_by_id": row.created_by_id,
            "created_at": row.created_at.isoformat(), "digest": row.digest,
            "source_versions": row.source_versions, "parent_ids": row.parent_ids,
            "payload": row.payload, "result": row.result,
            "freshness": "STALE" if stale else "CURRENT", "stale_reasons": stale,
            "review": {"decision": decision.decision, "decided_by_id": decision.decided_by_id,
                       "rationale": decision.rationale} if decision else None,
            "clinical_activation": False}


def save(db, case_id, user_id, request, result, source_ids=(), parent_ids=()):
    if len(records(db, case_id)) >= MAX_RECORDS:
        fail("RESEARCH_RECORD_LIMIT_REACHED", 413)
    parents = sorted(set([*request.parent_ids, *parent_ids]))
    versions = {}
    for pid in parents:
        parent = artifact(db, case_id, pid)
        require_fresh(db, parent)
        versions.update(parent.source_versions)
    available_versions = source_versions(db, case_id) if source_ids else {}
    for sid in sorted(set(source_ids)):
        source(db, case_id, sid)
        versions[str(sid)] = available_versions[str(sid)]
    expected = getattr(request, "expected_source_versions", None)
    if expected is not None and expected != versions:
        fail("EVIDENCE_CHANGED_DURING_EXPORT", 409)
    if len(versions) > MAX_SOURCES:
        fail("RESEARCH_SOURCE_LIMIT_EXCEEDED", 413)
    payload = request.model_dump(mode="json")
    if request.kind == "hospital_sandbox":
        payload.pop("message", None)
        payload["message_sha256"] = result["message_sha256"]
    bound = {"case_id": case_id, "kind": request.kind, "payload": payload,
             "result": result, "source_versions": versions, "parent_ids": parents}
    row = ResearchArtifact(case_id=case_id, kind=request.kind, title=request.title, created_by_id=user_id,
                           payload=payload, result=result, source_versions=versions, parent_ids=parents, digest=digest(bound))
    db.add(row)
    db.flush()
    db.add(AuditEvent(user_id=user_id, action="RESEARCH_ARTIFACT_CREATED", resource_type="CASE", resource_id=str(case_id),
                      details={"case_id": case_id, "artifact_id": row.id, "kind": row.kind, "sha256": row.digest}))
    db.flush()
    return public_record(db, row)


def evidence_version(db, case_id):
    sources = db.query(UploadedFile).filter_by(case_id=case_id).order_by(UploadedFile.id).limit(MAX_SOURCES + 1).all()
    if len(sources) > MAX_SOURCES:
        fail("EVIDENCE_VERSION_SOURCE_LIMIT_EXCEEDED", 413)
    versions = source_versions(db, case_id)
    return {"sha256": digest(versions), "source_versions": versions,
            "active_source_ids": [s.id for s in sources if eligible_upload(s, case_id)]}


def measurement_series(db, case_id, measurement_ids):
    from app.services.report_runs import superseded_report_run_ids
    if len(set(measurement_ids)) != len(measurement_ids):
        fail("DUPLICATE_MEASUREMENTS")
    overrides, _ = correction_index(db, case_id)
    superseded = superseded_report_run_ids(db, [case_id])
    points, identity, hashes = [], None, set()
    for mid in measurement_ids:
        m = case_row(db, MedicalMeasurement, mid, case_id)
        upload = source(db, case_id, m.source_file_id)
        finding = case_row(db, Finding, m.finding_id, case_id)
        run = finding.inference_run
        latest = max(finding.reviews, key=lambda r: (r.reviewed_at, r.id), default=None)
        review_status = latest.review_status if latest else finding.review_status.value
        if (run is None or run.case_id != case_id or run.file_id != upload.id or run.id in superseded or finding.failure_reason or
                review_status in {"REJECTED", "REJECT", "ERROR", "ABSTAIN", "NOT_ELIGIBLE"}):
            fail("MEASUREMENT_NOT_CURRENT_ELIGIBLE_EVIDENCE")
        view = effective_record({k: getattr(m, k) for k in MEASUREMENT_FIELDS.values()}, overrides.get(mid, []), MEASUREMENT_FIELDS)
        if view["correction_state"] == "REMOVED_IN_EFFECTIVE_VIEW":
            fail("MEASUREMENT_REMOVED_BY_REVIEW")
        e = view["effective"]
        if (e.get("result_operator") or "=") != "=":
            fail("CENSORED_MEASUREMENT_NOT_COMPARABLE")
        key = (m.name.casefold(), e["unit"], e.get("specimen"), e.get("laboratory_method"))
        if identity is not None and key != identity:
            fail("MEASUREMENT_IDENTITY_OR_UNIT_MISMATCH")
        identity = key
        date = m.documented_date
        if not date:
            fail("DOCUMENTED_COLLECTION_DATE_REQUIRED")
        try:
            day = datetime.strptime(date, "%Y-%m-%d").date().toordinal()
        except ValueError:
            fail("INVALID_COLLECTION_DATE")
        # Exact duplicate bytes cannot establish another examination.
        if upload.file_hash in hashes:
            fail("DUPLICATE_SOURCE_BYTES")
        hashes.add(upload.file_hash)
        points.append({"measurement_id": mid, "source_id": upload.id, "date": date,
                       "day": day, "value": e["value"], "unit": e["unit"], "name": m.name,
                       "anatomy_system": m.anatomy_system, "modality": upload.modality.value,
                       "finding_id": m.finding_id})
    points.sort(key=lambda p: (p["day"], p["measurement_id"]))
    if len({p["day"] for p in points}) != len(points):
        fail("DISTINCT_COLLECTION_DATES_REQUIRED")
    return points


def impact_preview(db, case_id, request):
    from app.models.entities import Case
    from app.services.universal_evidence import build_graph
    graph = build_graph(db.get(Case, case_id), db)
    if graph["truncated"]:
        fail("IMPACT_GRAPH_TRUNCATED", 413)
    if request.review_id is not None:
        review = db.get(HumanReview, request.review_id)
        if review is None:
            fail("RESEARCH_REFERENCE_NOT_IN_CASE", 404)
        finding = case_row(db, Finding, review.finding_id, case_id)
        _, upload = finding_source(db, case_id, finding.id)
        roots = [f"measurement:{c['target_measurement_id']}" for c in (review.correction_payload or {}).get("measurement_corrections", [])]
        roots += [f"statement:{c['target_statement_id']}" for c in (review.correction_payload or {}).get("entity_corrections", [])]
        if not roots:
            fail("NO_CORRECTION_TO_PREVIEW")
    else:
        upload = source(db, case_id, request.source_id, active=False)
        roots = [f"upload:{upload.id}"]
    affected = set(roots)
    for _ in range(len(graph["nodes"])):
        new = {edge["target"] for edge in graph["edges"] if edge["source"] in affected}
        if new.issubset(affected):
            break
        affected |= new
    rows = records(db, case_id)
    products = {r.id for r in rows if str(upload.id) in r.source_versions}
    for _ in rows:
        products |= {r.id for r in rows if set(r.parent_ids) & products}
    return {"source_id": upload.id, "roots": roots,
            "affected_evidence": [n for n in graph["nodes"] if n["id"] in affected],
            "affected_products": [{"id": r.id, "kind": r.kind, "title": r.title} for r in rows if r.id in products],
            "recompute_views": ["Case synthesis", "Historical comparisons", "Model input selections", "Research reports"],
            "precision": "Source-scoped conservative invalidation; sibling evidence may also be affected.",
            "export_notice": "Downloaded files cannot be recalled. Registered exports retain a digest and show stale status here.",
            "original_evidence_preserved": True}
