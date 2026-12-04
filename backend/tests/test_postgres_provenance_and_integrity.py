"""Opt-in live PostgreSQL tests for provenance JSON query execution, EXPLAIN plan, and UniqueViolation semantics."""

from __future__ import annotations

from datetime import datetime, timedelta
import os
import secrets

import pytest
from fastapi import HTTPException
from sqlalchemy import and_, create_engine, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import is_unique_violation
from app.routers.provenance import audit_details_case_id_expr
from app.models.entities import (
    AuditEvent,
    Base,
    Case,
    CaseMembership,
    CorrectionDecision,
    EvidenceStatus,
    Finding,
    HumanReview,
    ModalityType,
    QueuedJob,
    ReviewedDemographics,
    UploadedFile,
    User,
    UserRole,
    VerificationStatus,
)
from app.services.auth import get_password_hash
from app.services.file_storage import stored_duplicate

POSTGRES_URL = os.getenv("MEDTWIN_TEST_POSTGRES_URL", "").strip()
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="MEDTWIN_TEST_POSTGRES_URL is not set")


@pytest.fixture()
def pg_schema_session():
    schema = f"medtwin_prov_int_{secrets.token_hex(4)}"  # PostgreSQL reserves the "pg_" prefix for system schemas
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(POSTGRES_URL, connect_args={"options": f"-csearch_path={schema}"})
    Base.metadata.create_all(bind=engine)
    session = Session(bind=engine)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


def test_identical_uploads_at_the_same_time_store_one_record(pg_schema_session: Session):
    user = User(username="same_bytes", email="same-bytes@test.medtwin", hashed_password="unused", role=UserRole.CLINICIAN)
    case = Case(pseudonymous_id="SAME-BYTES")
    pg_schema_session.add(user)
    pg_schema_session.flush()
    case.created_by_id = user.id
    pg_schema_session.add(case)
    pg_schema_session.commit()
    case_id, digest, engine = case.id, "ab" * 32, pg_schema_session.get_bind()

    with Session(engine) as first, Session(engine) as second:
        assert stored_duplicate(first, case_id, digest, ModalityType.REPORT) is None
        record = UploadedFile(case_id=case_id, filename="a.txt", stored_filename="a.txt", file_path="a.txt", file_hash=digest,
                              file_size_bytes=1, mime_type="text/plain", modality=ModalityType.REPORT)
        first.add(record)
        first.flush()
        with pytest.raises(HTTPException) as refused:  # at once: the upload routes must not wait on their event loop
            stored_duplicate(second, case_id, digest, ModalityType.REPORT)
        assert refused.value.status_code == 409
        second.rollback()
        first.commit()
        assert stored_duplicate(second, case_id, digest, ModalityType.REPORT).id == record.id


def test_postgres_provenance_query_execution_parity_and_explain(pg_schema_session: Session):
    ts = datetime(2099, 3, 1, 0, 0, 0)
    own_case_id = 42
    foreign_case_id = 99

    ev_case = AuditEvent(
        action="CASE_CREATED",
        resource_type="CASE",
        resource_id=str(own_case_id),
        details={"case_id": own_case_id},
        timestamp=ts,
    )
    ev_order = AuditEvent(
        action="ORDER_CREATED",
        resource_type="ORDER",
        resource_id="501",
        details={"case_id": own_case_id},
        timestamp=ts + timedelta(seconds=1),
    )
    ev_lab = AuditEvent(
        action="LAB_REPORT_RECORDED",
        resource_type="LAB_REPORT",
        resource_id="601",
        details={"case_id": str(own_case_id)},
        timestamp=ts + timedelta(seconds=2),
    )
    ev_foreign_case = AuditEvent(
        action="FOREIGN_CASE_SPOOF",
        resource_type="CASE",
        resource_id=str(foreign_case_id),
        details={"case_id": own_case_id},
        timestamp=ts + timedelta(seconds=3),
    )
    ev_other = AuditEvent(
        action="CASE_CREATED",
        resource_type="CASE",
        resource_id=str(foreign_case_id),
        details={"case_id": foreign_case_id},
        timestamp=ts + timedelta(seconds=4),
    )
    pg_schema_session.add_all([ev_case, ev_order, ev_lab, ev_foreign_case, ev_other])
    pg_schema_session.commit()

    predicates = [
        and_(AuditEvent.resource_type == "CASE", AuditEvent.resource_id.in_([str(own_case_id)])),
        and_(
            audit_details_case_id_expr("postgresql") == str(own_case_id),
            or_(AuditEvent.resource_type != "CASE", AuditEvent.resource_id == str(own_case_id)),
        ),
    ]
    stmt = (
        select(AuditEvent)
        .where(or_(*predicates))
        .order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc())
        .limit(2)
    )
    rows = list(pg_schema_session.scalars(stmt).all())
    assert [row.action for row in rows] == ["LAB_REPORT_RECORDED", "ORDER_CREATED"]

    full_rows = list(pg_schema_session.scalars(stmt.limit(50)).all())
    assert [row.action for row in full_rows] == ["LAB_REPORT_RECORDED", "ORDER_CREATED", "CASE_CREATED"]

    # The psycopg dialect compiles to %(name)s placeholders, which text() does not bind; render literal values instead.
    compiled = stmt.compile(dialect=pg_schema_session.bind.dialect, compile_kwargs={"literal_binds": True})
    explain_json = pg_schema_session.execute(text(f"EXPLAIN (FORMAT JSON) {compiled.string}")).scalar_one()
    assert isinstance(explain_json, list) and len(explain_json) == 1
    assert "Plan" in explain_json[0]

    pg_schema_session.execute(text("SET LOCAL enable_seqscan = off"))
    idx_explain_json = pg_schema_session.execute(text(f"EXPLAIN (FORMAT JSON) {compiled.string}")).scalar_one()
    idx_text = str(idx_explain_json)
    assert "idx_audit_resource" in idx_text
    assert "idx_audit_details_case_id" in idx_text
    pg_schema_session.rollback()


def test_postgres_unique_violation_and_unrelated_integrity_error(pg_schema_session: Session):
    cred = get_password_hash("Synthetic" + "Pass" + "987!")
    u1 = User(
        username="pg_dup_user",
        email="pg_u1@test.medtwin",
        hashed_password=cred,
        full_name="PG User 1",
        role=UserRole.CLINICIAN,
        verification_status=VerificationStatus.VERIFIED,
        is_active=True,
    )
    pg_schema_session.add(u1)
    pg_schema_session.commit()

    # Duplicate username UniqueViolation (23505)
    pg_schema_session.add(
        User(
            username="pg_dup_user",
            email="pg_u2@test.medtwin",
            hashed_password=cred,
            full_name="PG User 2",
            role=UserRole.CLINICIAN,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )
    )
    with pytest.raises(IntegrityError) as user_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        user_exc.value,
        constraint_names={"ix_users_username", "users_username_key"},
    ) is True

    # NotNullViolation (23502) must return False
    pg_schema_session.add(
        User(
            username=None,
            email="pg_null@test.medtwin",
            hashed_password=cred,
            full_name="PG Null",
            role=UserRole.CLINICIAN,
            verification_status=VerificationStatus.VERIFIED,
            is_active=True,
        )
    )
    with pytest.raises(IntegrityError) as null_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        null_exc.value,
        constraint_names={"ix_users_username", "users_username_key"},
    ) is False

    # Case pseudonymous_id UniqueViolation
    c1 = Case(pseudonymous_id="PG-CASE-DUP-1", created_by_id=u1.id)
    pg_schema_session.add(c1)
    pg_schema_session.commit()
    pg_schema_session.add(Case(pseudonymous_id="PG-CASE-DUP-1", created_by_id=u1.id))
    with pytest.raises(IntegrityError) as case_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        case_exc.value,
        constraint_names={"ix_cases_pseudonymous_id", "cases_pseudonymous_id_key"},
    ) is True

    # ReviewedDemographics uq_demographics_case_revision UniqueViolation
    d1 = ReviewedDemographics(case_id=c1.id, revision=1, sex="F", reason="Baseline demographics check", reviewed_by_id=u1.id)
    pg_schema_session.add(d1)
    pg_schema_session.commit()
    pg_schema_session.add(
        ReviewedDemographics(case_id=c1.id, revision=1, sex="M", reason="Duplicate revision check", reviewed_by_id=u1.id)
    )
    with pytest.raises(IntegrityError) as demo_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        demo_exc.value,
        constraint_names={"uq_demographics_case_revision"},
    ) is True

    # CaseMembership uq_case_membership UniqueViolation
    u2 = User(
        username="pg_member_user",
        email="pg_member@test.medtwin",
        hashed_password=cred,
        full_name="PG Member",
        role=UserRole.CLINICIAN,
        verification_status=VerificationStatus.VERIFIED,
        is_active=True,
    )
    pg_schema_session.add(u2)
    pg_schema_session.commit()
    pg_schema_session.add(CaseMembership(case_id=c1.id, user_id=u2.id, role="VIEWER", granted_by_id=u1.id))
    pg_schema_session.commit()
    pg_schema_session.add(CaseMembership(case_id=c1.id, user_id=u2.id, role="EDITOR", granted_by_id=u1.id))
    with pytest.raises(IntegrityError) as mem_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        mem_exc.value,
        constraint_names={"uq_case_membership"},
    ) is True

    # CorrectionDecision review_id UniqueViolation
    uf = UploadedFile(
        case_id=c1.id,
        filename="pg.txt",
        stored_filename="pg.txt",
        file_path="pg.txt",
        file_hash="0" * 64,
        mime_type="text/plain",
        file_size_bytes=10,
        modality=ModalityType.IMAGE,
        is_associated=True,
    )
    pg_schema_session.add(uf)
    pg_schema_session.flush()
    finding = Finding(
        case_id=c1.id,
        modality=ModalityType.IMAGE,
        category="general",
        label="PG Finding",
        mapping_status="NOT_MAPPABLE: synthetic PostgreSQL integrity fixture",  # required (nullable=False)
    )
    pg_schema_session.add(finding)
    pg_schema_session.flush()
    review = HumanReview(
        finding_id=finding.id,
        reviewer_id=u1.id,
        review_status=EvidenceStatus.PENDING_HUMAN_REVIEW,
    )
    pg_schema_session.add(review)
    pg_schema_session.flush()
    pg_schema_session.add(
        CorrectionDecision(review_id=review.id, decided_by_id=u1.id, decision="APPROVED", rationale="PG test.")
    )
    pg_schema_session.commit()

    pg_schema_session.add(
        CorrectionDecision(review_id=review.id, decided_by_id=u1.id, decision="REJECTED", rationale="PG dup.")
    )
    with pytest.raises(IntegrityError) as rev_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        rev_exc.value,
        constraint_names={"ix_correction_decisions_review_id", "correction_decisions_review_id_key"},
    ) is True

    # QueuedJob constraint-specific UniqueViolation isolation:
    # idempotency_key vs uq_queued_jobs_active_key vs uq_queued_jobs_identity
    j1 = QueuedJob(
        job_identity="pg-job-id-1",
        kind="UPLOAD_ANALYSIS",
        status="QUEUED",
        resource="CPU",
        case_id=c1.id,
        file_id=uf.id,
        payload={"file_id": uf.id},
        idempotency_key="pg-idem-1",
        active_key="UPLOAD_ANALYSIS:pg:1",
        requested_by_id=u1.id,
    )
    pg_schema_session.add(j1)
    pg_schema_session.commit()

    pg_schema_session.add(
        QueuedJob(
            job_identity="pg-job-id-2",
            kind="UPLOAD_ANALYSIS",
            status="QUEUED",
            resource="CPU",
            case_id=c1.id,
            file_id=uf.id,
            payload={"file_id": uf.id},
            idempotency_key="pg-idem-1",
            active_key="UPLOAD_ANALYSIS:pg:2",
            requested_by_id=u1.id,
        )
    )
    with pytest.raises(IntegrityError) as job_idem_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        job_idem_exc.value,
        constraint_names={"queued_jobs_idempotency_key_key", "ix_queued_jobs_idempotency_key"},
    ) is True
    assert is_unique_violation(
        job_idem_exc.value,
        constraint_names={"uq_queued_jobs_active_key"},
    ) is False

    pg_schema_session.add(
        QueuedJob(
            job_identity="pg-job-id-3",
            kind="UPLOAD_ANALYSIS",
            status="QUEUED",
            resource="CPU",
            case_id=c1.id,
            file_id=uf.id,
            payload={"file_id": uf.id},
            idempotency_key=None,
            active_key="UPLOAD_ANALYSIS:pg:1",
            requested_by_id=u1.id,
        )
    )
    with pytest.raises(IntegrityError) as job_active_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        job_active_exc.value,
        constraint_names={"uq_queued_jobs_active_key"},
    ) is True
    assert is_unique_violation(
        job_active_exc.value,
        constraint_names={"queued_jobs_idempotency_key_key", "ix_queued_jobs_idempotency_key"},
    ) is False

    pg_schema_session.add(
        QueuedJob(
            job_identity="pg-job-id-1",
            kind="UPLOAD_ANALYSIS",
            status="QUEUED",
            resource="CPU",
            case_id=c1.id,
            file_id=uf.id,
            payload={"file_id": uf.id},
            idempotency_key=None,
            active_key="UPLOAD_ANALYSIS:pg:3",
            requested_by_id=u1.id,
        )
    )
    with pytest.raises(IntegrityError) as job_ident_exc:
        pg_schema_session.commit()
    pg_schema_session.rollback()
    assert is_unique_violation(
        job_ident_exc.value,
        constraint_names={"queued_jobs_idempotency_key_key", "ix_queued_jobs_idempotency_key"},
    ) is False
    assert is_unique_violation(
        job_ident_exc.value,
        constraint_names={"uq_queued_jobs_active_key"},
    ) is False
