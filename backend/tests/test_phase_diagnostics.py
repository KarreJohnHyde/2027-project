"""Synthetic source inspection, bounded timings and durable retry contracts."""
import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text

from app.models.entities import Case, Finding, MedicalMeasurement, UploadedFile, ModalityType
from app.services import performance, job_queue
from tests.conftest import get_auth_headers


def test_http_timings_never_store_concrete_paths_or_query_values():
    messages = []
    async def app(scope, receive, send):
        scope["route"] = SimpleNamespace(path="/cases/{case_id}")
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})
    async def send(message): messages.append(message)
    scope = {"type": "http", "method": "GET", "path": "/cases/PRIVATE_MARKER", "query_string": b"secret=PRIVATE_MARKER"}
    asyncio.run(performance.PerformanceMiddleware(app)(scope, None, send))
    assert any(k == b"server-timing" for k, _ in messages[0]["headers"])
    assert "PRIVATE_MARKER" not in str(performance.snapshot())
    with performance.capture() as trace:
        with pytest.raises(ValueError), performance.span("inference"): raise ValueError("PRIVATE_MARKER")
    assert trace["stages"]["inference"]["failures"] == 1
    assert "PRIVATE_MARKER" not in str(trace)
    for index in range(300): performance.record(f"synthetic:{index}", .001)
    assert len(performance.snapshot()["series"]) <= 256


def test_diagnostic_migration_preserves_legacy_rows():
    from app.migrations import run_migrations
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as db:
        db.execute(text("CREATE TABLE queued_jobs (id INTEGER PRIMARY KEY, status VARCHAR(16), payload JSON)"))
        db.execute(text("INSERT INTO queued_jobs VALUES (1, 'QUEUED', '{}')"))
    run_migrations(engine)
    assert not run_migrations(engine)
    with engine.connect() as db:
        assert db.execute(text("SELECT id, status, diagnostics FROM queued_jobs")).one() == (1, "QUEUED", None)
    engine.dispose()


@pytest.mark.private_workspace
def test_persisted_timings_case_scope_and_idempotent_manual_retry(client, db_session, test_users, monkeypatch):
    actor = test_users["clinician_a"]
    case = Case(pseudonymous_id="SYNTHETIC-DIAGNOSTICS", created_by_id=actor.id)
    db_session.add(case); db_session.commit()
    def work(db, job, context):
        with performance.span("preprocessing"): context.progress(20, "Preparing synthetic control")
        return {"synthetic_control": True}
    monkeypatch.setitem(job_queue.HANDLERS, "DIAGNOSTIC_CONTROL", work)
    job, _ = job_queue.enqueue(db_session, "DIAGNOSTIC_CONTROL", payload={}, requested_by=actor, case_id=case.id)
    claimed = job_queue._claim(db_session, "synthetic-worker", job_id=job.id)
    job_queue.run_claimed(db_session,claimed,"synthetic-worker",execution_claim=job_queue.claim_identity(claimed))
    headers = get_auth_headers(actor)
    result = client.get(f"/api/v1/jobs/{job.id}/diagnostics", headers=headers)
    assert result.status_code == 200
    assert result.json()["timings"]["attempts"][0]["stages"]["preprocessing"]["calls"] == 1
    assert client.get(f"/api/v1/jobs/{job.id}/diagnostics", headers=get_auth_headers(test_users["clinician_b"])).status_code == 403
    assert client.post(f"/api/v1/jobs/{job.id}/retry", headers=headers).status_code == 409
    job.status = "FAILED"; db_session.commit()
    first = client.post(f"/api/v1/jobs/{job.id}/retry", headers={**headers, "X-Request-ID": "synthetic-retry"})
    again = client.post(f"/api/v1/jobs/{job.id}/retry", headers=headers)
    assert first.status_code == again.status_code == 200
    assert first.json()["job"]["id"] == again.json()["job"]["id"] != job.id
    assert first.json()["job"]["diagnostics"]["request_id"] == "synthetic-retry"


@pytest.mark.private_workspace
def test_source_inspection_preserves_original_and_refuses_cross_case(client, db_session, test_users):
    actor = test_users["clinician_a"]
    case = Case(pseudonymous_id="SYNTHETIC-INSPECTOR", created_by_id=actor.id)
    db_session.add(case); db_session.flush()
    source = UploadedFile(case_id=case.id, filename="synthetic.txt", stored_filename="synthetic.txt", file_path="synthetic.txt",
                          file_hash="a"*64, file_size_bytes=5, mime_type="text/plain", modality=ModalityType.REPORT, is_associated=True)
    finding = Finding(case_id=case.id, modality=ModalityType.REPORT, category="Synthetic", label="Control", mapping_status="UNASSOCIATED", is_demo=True)
    db_session.add_all([source, finding]); db_session.flush()
    value = MedicalMeasurement(case_id=case.id, source_file_id=source.id, finding_id=finding.id, name="synthetic", display_name="Synthetic value",
                               value=3, unit="fixture_unit", raw_value="3", raw_unit="fixture_unit", source_span="SYNTHETIC CONTROL", source_span_start=0, source_span_end=17, source_page=2)
    db_session.add(value); db_session.commit()
    url = f"/api/v1/cases/{case.id}/evidence/measurement/{value.id}"
    response = client.get(url, headers=get_auth_headers(actor))
    assert response.status_code == 200
    assert response.json()["original"]["value"] == 3
    assert response.json()["source"]["page"] == 2 and response.json()["source"]["active"]
    assert "file_path" not in response.text
    assert client.get(url, headers=get_auth_headers(test_users["clinician_b"])).status_code == 403
    source.withdrawn_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc); db_session.commit()
    assert client.get(url, headers=get_auth_headers(actor)).json()["source"]["active"] is False
