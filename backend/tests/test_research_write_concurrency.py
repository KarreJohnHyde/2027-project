"""Real SQLCipher snapshot collisions with independent worker metadata writes."""
import pytest
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import event, update
from sqlalchemy.exc import OperationalError, IntegrityError
from sqlalchemy.orm import Session

from app.database import Base, build_engine
from app.models.entities import Case, User, UserRole, VerificationStatus, UploadedFile, ModalityType, AuditEvent
from app.models.research_lab import ResearchArtifact
from app.routers import research_lab as routes
from app.schemas.research_lab import EvidenceSnapshot
from app.services import research_lab_core as core, worker_registry as registry


@pytest.fixture
def lab_store(tmp_path):
    engine = build_engine(f"sqlite:///{(tmp_path/'concurrent.db').as_posix()}", "sqlcipher", "x'"+"42"*32+"'")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        user = User(username="synthetic-concurrent", email="synthetic@example.invalid", full_name="Synthetic control",
                    hashed_password="not-a-login", role=UserRole.CLINICIAN,
                    verification_status=VerificationStatus.VERIFIED, is_active=True)
        db.add(user); db.flush()
        case = Case(pseudonymous_id="SYNTHETIC-CONCURRENCY", created_by_id=user.id)
        db.add(case); db.flush()
        source = UploadedFile(case_id=case.id, filename="synthetic.txt", stored_filename="synthetic.txt", file_path="/synthetic",
                              file_hash="a"*64, file_size_bytes=1, mime_type="text/plain", modality=ModalityType.REPORT, is_associated=True)
        db.add(source); db.commit()
        ids = user.id, case.id, source.id
    identity = registry.register(engine, ["UPLOAD_ANALYSIS"])
    yield engine, identity, ids
    engine.dispose()


def request(source_id):
    return EvidenceSnapshot(kind="evidence_snapshot", title="Synthetic collision control", source_ids=[source_id], purpose="summary")


def collide(engine, identity):
    calls = []
    def before(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_lab_artifacts") and not calls:
            calls.append(1)
            assert registry.pulse(engine, identity)
    return before, calls


def test_real_snapshot_upgrade_rejects_after_independent_heartbeat(lab_store):
    engine, identity, (user_id, case_id, source_id) = lab_store
    before, calls = collide(engine, identity)
    event.listen(engine, "before_cursor_execute", before)
    try:
        with Session(engine) as db:
            with pytest.raises(OperationalError) as caught:
                with db.begin_nested():
                    core.save(db, case_id, user_id, request(source_id), {"state":"SYNTHETIC_CONTROL"}, [source_id])
            # This SQLCipher binding collapses the stale-snapshot error to 5.
            assert caught.value.orig.sqlite_errorcode in {5, 517}
            db.rollback()
            assert calls == [1] and db.query(ResearchArtifact).count() == 0
    finally:
        event.remove(engine, "before_cursor_execute", before)


def test_record_creation_revalidates_after_one_real_heartbeat_collision(lab_store):
    engine, identity, (user_id, case_id, source_id) = lab_store
    before, calls = collide(engine, identity)
    event.listen(engine, "before_cursor_execute", before)
    try:
        with Session(engine) as db:
            user = db.get(User, user_id)
            result = routes.create(case_id, request(source_id), db, user)
            assert result["freshness"] == "CURRENT" and calls == [1]
            assert db.query(ResearchArtifact).count() == 1
            assert db.query(AuditEvent).filter_by(action="RESEARCH_ARTIFACT_CREATED").count() == 1
    finally:
        event.remove(engine, "before_cursor_execute", before)


def test_persistent_collision_stops_after_two_metadata_attempts(lab_store):
    engine, identity, (user_id, case_id, source_id) = lab_store
    calls = []
    def before(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_lab_artifacts"):
            calls.append(1)
            assert registry.pulse(engine, identity)
    event.listen(engine, "before_cursor_execute", before)
    try:
        with Session(engine) as db:
            with pytest.raises(HTTPException) as caught:
                routes.create(case_id, request(source_id), db, db.get(User, user_id))
            assert caught.value.status_code == 503 and caught.value.detail == "RESEARCH_STORAGE_BUSY_RETRY"
            assert caught.value.headers == {"Retry-After":"1"} and len(calls) == 2
            assert db.query(ResearchArtifact).count() == db.query(AuditEvent).count() == 0
    finally:
        event.remove(engine, "before_cursor_execute", before)


@pytest.mark.parametrize("change", ["withdraw_source", "deactivate_user"])
def test_retry_rechecks_source_and_authorization_in_new_snapshot(lab_store, change):
    engine, identity, (user_id, case_id, source_id) = lab_store
    calls = []
    def before(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_lab_artifacts") and not calls:
            calls.append(1)
            with engine.begin() as writer:
                if change == "withdraw_source":
                    writer.execute(update(UploadedFile).where(UploadedFile.id == source_id).values(withdrawn_at=datetime.utcnow()))
                else:
                    writer.execute(update(User).where(User.id == user_id).values(is_active=False))
    event.listen(engine, "before_cursor_execute", before)
    try:
        with Session(engine) as db:
            with pytest.raises(HTTPException) as caught:
                routes.create(case_id, request(source_id), db, db.get(User, user_id))
            assert caught.value.detail == ("RESEARCH_SOURCE_INACTIVE" if change == "withdraw_source" else "ACTIVE_RESEARCH_REQUESTER_REQUIRED")
            assert len(calls) == 1 and db.query(ResearchArtifact).count() == db.query(AuditEvent).count() == 0
    finally:
        event.remove(engine, "before_cursor_execute", before)


def test_commit_failure_is_never_replayed(lab_store, monkeypatch):
    engine, identity, (user_id, case_id, source_id) = lab_store
    calls = []
    with Session(engine) as db:
        def uncertain_commit():
            calls.append(1)
            raise OperationalError("PRIVATE_SQL_SENTINEL", {}, RuntimeError("PRIVATE_DRIVER_SENTINEL"))
        monkeypatch.setattr(db, "commit", uncertain_commit)
        with pytest.raises(OperationalError):
            routes.create(case_id, request(source_id), db, db.get(User, user_id))
        assert calls == [1]
        db.rollback()
        assert db.query(ResearchArtifact).count() == db.query(AuditEvent).count() == 0


def test_nonbusy_driver_error_is_never_replayed(lab_store):
    engine, identity, (user_id, case_id, source_id) = lab_store
    calls = []
    def before(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_lab_artifacts"):
            calls.append(1)
            raise OperationalError("PRIVATE_SQL_SENTINEL", {}, RuntimeError("PRIVATE_DRIVER_SENTINEL"))
    event.listen(engine, "before_cursor_execute", before)
    try:
        with Session(engine) as db:
            with pytest.raises(OperationalError):
                routes.create(case_id, request(source_id), db, db.get(User, user_id))
            assert calls == [1]
            db.rollback()
    finally:
        event.remove(engine, "before_cursor_execute", before)


def test_engine_hides_bound_values_in_driver_error(lab_store):
    engine, identity, _ = lab_store
    with Session(engine) as db:
        db.add(User(username=None, full_name="PRIVATE_PATIENT_SENTINEL", hashed_password="not-a-login"))
        with pytest.raises(IntegrityError) as caught:
            db.flush()
        assert engine.hide_parameters and "PRIVATE_PATIENT_SENTINEL" not in str(caught.value)
        db.rollback()


def test_specific_database_handler_consumes_error_without_asgi_rethrow(caplog):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.main import app
    from sqlalchemy.exc import SQLAlchemyError
    application = FastAPI()
    application.add_exception_handler(SQLAlchemyError, app.exception_handlers[SQLAlchemyError])
    @application.get("/synthetic-database-fault")
    def fail():
        raise OperationalError("PRIVATE_SQL_SENTINEL", {"value":"PRIVATE_PARAM_SENTINEL"}, RuntimeError("PRIVATE_DRIVER_SENTINEL"))
    with TestClient(application) as client:  # default raise_server_exceptions=True must still receive a response
        response = client.get("/synthetic-database-fault")
    assert response.status_code == 500 and response.json()["error_code"] == "INTERNAL_ERROR"
    assert "SENTINEL" not in response.text and "SENTINEL" not in caplog.text
