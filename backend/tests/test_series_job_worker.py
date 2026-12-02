"""Head CT series inference as a durable background job: queued and completed by the worker, per-slice progress and
cancellation, re-authorization at execution, no database connection held while computing, one active job per series,
lease renewal for long jobs, and the inference thread budget.

The network, its applicability reference and the DICOM slices are synthetic fixtures generated in the tests (see
test_head_ct_per_slice_series); none of it is patient evidence."""

import threading
import time
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

pytest.importorskip("torch")
pytest.importorskip("torchvision.models")

from app.database import Base, release_connection  # noqa: E402
from app.models.entities import CaseMembership, Finding, InferenceRun, QueuedJob  # noqa: E402
from app.services import job_handlers, job_queue, model_inference, torch_runtime  # noqa: E402
from app.services.analysis_runner import AnalysisNotPermitted  # noqa: E402
from tests.conftest import get_auth_headers  # noqa: E402
from tests.test_head_ct_per_slice_series import MODEL_ID, _case, per_slice_registry  # noqa: E402,F401 - fixture
from tests.test_head_ct_series import _head, _upload_series  # noqa: E402

URL = "/api/v1/cases/{case_id}/dicom-series/research-inference"


def _series_request(client, headers, case_id, ids):
    return client.post(URL.format(case_id=case_id), headers=headers,
                       json={"upload_ids": ids, "model_id": MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"})


def _runs(db_session, case_id):
    return db_session.query(InferenceRun).filter(InferenceRun.case_id == case_id, InferenceRun.model_name == MODEL_ID).all()


def _wait_for_admission(db_session, job_id, operation):
    """Poll an unstarted synthetic job as the real worker does; never retry compute.

    Real host headroom and coordination can defer a claim. These functional
    controls retain the real guard rather than assuming immediate eligibility.
    Any started/terminal outcome returns immediately to the original assertions.
    """
    deadline = time.monotonic() + 60
    while True:
        result = operation()
        if result is not None:
            return result
        row = db_session.get(QueuedJob, job_id, populate_existing=True)
        assert row.status == "QUEUED" and row.attempts == 0, "Deferral must not start or consume an attempt"
        release_connection(db_session)
        if time.monotonic() >= deadline:
            from app.services import memory_admission
            pytest.fail(f"Synthetic job was not admitted within 60s: {memory_admission.check()}")
        time.sleep(0.1)


def test_worker_mode_queues_the_series_and_the_worker_saves_the_result(client, db_session, test_users, per_slice_registry, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    owner = test_users["clinician_a"]
    headers = get_auth_headers(owner)
    case = _case(db_session, owner, "HEAD-CT-SERIES-WORKER")
    ids = _upload_series(client, headers, case.id, [_head(1100 + index) for index in range(4)])
    queued = _series_request(client, headers, case.id, ids)
    assert queued.status_code == 202, queued.text
    job = queued.json()["queued_job"]
    assert job["status"] == "QUEUED" and job["kind"] == "RESEARCH_SERIES_INFERENCE" and job["execution_mode"] == "worker"
    assert _runs(db_session, case.id) == [], "nothing is computed or recorded by the request itself"
    # The same files in another order are the same series: the queued job is reused, not duplicated.
    again = _series_request(client, headers, case.id, list(reversed(ids)))
    assert again.status_code == 202 and again.json()["queued_job"]["id"] == job["id"]

    processed = _wait_for_admission(db_session, job["id"], lambda: job_queue.process_next(db_session, "test-worker"))
    assert processed.id == job["id"] and processed.status == "SUCCEEDED", processed.last_error
    stored = client.get(f"/api/v1/jobs/{job['id']}", headers=headers).json()
    assert stored["status"] == "SUCCEEDED" and stored["progress"] == 100 and stored["attempts"] == 1
    assert stored["started_at"] and stored["finished_at"]
    run = client.get(f"/api/v1/research-inference/{stored['result_ref']['inference_run_id']}", headers=headers).json()
    assert run["status"] == "COMPLETED"
    assert run["research_output"]["type"] == "series_slice_multilabel" and len(run["research_output"]["slices"]) == 4
    assert [item["upload_id"] for item in run["research_output"]["slices"]] == ids
    assert run["findings"][0]["review_status"] == "PENDING_HUMAN_REVIEW"
    listed = client.get(f"/api/v1/cases/{case.id}/jobs", headers=headers).json()
    assert [(item["id"], item["status"]) for item in listed] == [(job["id"], "SUCCEEDED")]
    # A finished job does not block a deliberate new run of the same series.
    rerun = _series_request(client, headers, case.id, ids)
    assert rerun.status_code == 202 and rerun.json()["queued_job"]["id"] != job["id"]


def test_the_series_is_computed_without_holding_a_connection_and_each_slice_is_reported(
        client, db_session, test_users, per_slice_registry, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    monkeypatch.setattr(job_handlers, "SLICE_PROGRESS_INTERVAL_SECONDS", 0)
    owner = test_users["clinician_a"]
    headers = get_auth_headers(owner)
    case = _case(db_session, owner, "HEAD-CT-SERIES-PROGRESS")
    ids = _upload_series(client, headers, case.id, [_head(1200 + index) for index in range(4)])
    job_id = _series_request(client, headers, case.id, ids).json()["queued_job"]["id"]
    observed = {"at_start": None, "checkpoints": []}
    original = model_inference.run_head_ct_series

    def observing(model, prepared, progress=None):
        observed["at_start"] = db_session.in_transaction()

        def spy(done, total):
            observed["checkpoints"].append((done, total, db_session.in_transaction()))
            progress(done, total)
            row = db_session.get(QueuedJob, job_id)
            observed["checkpoints"][-1] += (row.progress, row.message)
            release_connection(db_session)

        return original(model, prepared, progress=spy)

    monkeypatch.setattr(model_inference, "run_head_ct_series", observing)
    assert _wait_for_admission(db_session, job_id, lambda: job_queue.process_next(db_session, "test-worker")).status == "SUCCEEDED"
    assert observed["at_start"] is False, "no transaction (and so no pooled connection) is open when computation starts"
    assert [(done, total) for done, total, *_ in observed["checkpoints"]] == [(1, 4), (2, 4), (3, 4), (4, 4)]
    assert all(open_ is False for _, _, open_, *_ in observed["checkpoints"]), "no transaction is held between slices"
    assert [percent for *_, percent, _message in observed["checkpoints"]] == [46, 62, 78, 95]
    assert observed["checkpoints"][-1][-1] == "Slice 4 of 4 processed"


def test_cancelling_a_running_series_stops_at_the_next_slice_and_records_nothing(
        client, db_session, test_users, per_slice_registry, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    monkeypatch.setattr(job_handlers, "SLICE_PROGRESS_INTERVAL_SECONDS", 0)
    owner = test_users["clinician_a"]
    headers = get_auth_headers(owner)
    case = _case(db_session, owner, "HEAD-CT-SERIES-CANCEL")
    ids = _upload_series(client, headers, case.id, [_head(1300 + index) for index in range(4)])
    job_id = _series_request(client, headers, case.id, ids).json()["queued_job"]["id"]
    slices_done = []
    original = model_inference.run_head_ct_series

    def cancel_after_first_slice(model, prepared, progress=None):
        def spy(done, total):
            slices_done.append(done)
            if done == 1:  # the requester cancels through the API while the first slice is being reported
                cancelled = client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers)
                assert cancelled.status_code == 200 and cancelled.json()["cancel_requested"] is True
            progress(done, total)

        return original(model, prepared, progress=spy)

    monkeypatch.setattr(model_inference, "run_head_ct_series", cancel_after_first_slice)
    finished = _wait_for_admission(db_session, job_id, lambda: job_queue.process_next(db_session, "test-worker"))
    assert finished.status == "CANCELLED" and slices_done == [1], "the worker stops at the first checkpoint after the request"
    assert _runs(db_session, case.id) == [] and db_session.query(Finding).filter(Finding.case_id == case.id).count() == 0
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers).status_code == 409


@pytest.mark.private_workspace  # with the shared workspace every account can open every case
def test_a_queued_series_is_refused_when_the_requester_lost_access_to_the_case(
        client, db_session, test_users, per_slice_registry, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    owner, member = test_users["clinician_a"], test_users["clinician_b"]
    case = _case(db_session, owner, "HEAD-CT-SERIES-REVOKED")
    ids = _upload_series(client, get_auth_headers(owner), case.id, [_head(1400 + index) for index in range(4)])
    membership = CaseMembership(case_id=case.id, user_id=member.id, role="EDITOR", granted_by_id=owner.id)
    db_session.add(membership)
    db_session.commit()
    queued = _series_request(client, get_auth_headers(member), case.id, ids)
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["queued_job"]["id"]
    db_session.delete(membership)  # access withdrawn while the job waits in the queue
    db_session.commit()
    computed = []
    monkeypatch.setattr(model_inference, "run_head_ct_series", lambda *args, **kwargs: computed.append(1))
    monkeypatch.setattr(model_inference, "execute_research_inference", lambda *args, **kwargs: computed.append(1))
    # The handler is called on the claimed job directly: run_claimed records any handler exception as FAILED, but its
    # rollback would also undo this test fixture's outer transaction.
    claimed = _wait_for_admission(db_session, job_id, lambda: job_queue._claim(db_session, "test-worker", job_id=job_id))
    context=job_queue.JobContext(db_session,claimed,"test-worker",60,execution_claim=job_queue.claim_identity(claimed))
    with pytest.raises(AnalysisNotPermitted, match="REQUESTER_NOT_AUTHORIZED"):
        job_handlers.research_series_inference(db_session, claimed, context)
    assert computed == [] and _runs(db_session, case.id) == []
    assert client.get(f"/api/v1/jobs/{job_id}", headers=get_auth_headers(member)).status_code == 403
    assert client.get(f"/api/v1/jobs/{job_id}", headers=get_auth_headers(owner)).status_code == 200


@job_queue.handler("TEST_ACTIVE_KEY")
def _active_key_handler(db, job, context):
    return {"ok": True}


@pytest.fixture
def file_engine(tmp_path):
    """A real temporary database: commits, rollbacks and a second connection behave as in the API and the worker."""
    engine = create_engine(f"sqlite:///{(tmp_path / 'queue.db').as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


def test_concurrent_identical_requests_cannot_create_two_active_jobs(file_engine, monkeypatch):
    Session = sessionmaker(bind=file_engine)
    with Session() as db:
        first, created = job_queue.enqueue(db, "TEST_ACTIVE_KEY", payload={"b": 2, "a": 1}, requested_by=None, file_id=7)
        assert created and first.active_key == job_queue.active_key("TEST_ACTIVE_KEY", 7, {"a": 1, "b": 2})
        # A request whose duplicate check ran before the first insert committed (the race) still gets the first job.
        real_lookup = job_queue._active_job
        lookups = []
        monkeypatch.setattr(job_queue, "_active_job", lambda session, key: lookups.append(key) or (None if len(lookups) == 1 else real_lookup(session, key)))
        raced, raced_created = job_queue.enqueue(db, "TEST_ACTIVE_KEY", payload={"a": 1, "b": 2}, requested_by=None, file_id=7)
        assert (raced.id, raced_created) == (first.id, False) and len(lookups) == 2
        monkeypatch.setattr(job_queue, "_active_job", real_lookup)
        assert db.query(QueuedJob).count() == 1
        # The database itself refuses a second active row with the same key.
        db.add(QueuedJob(kind="TEST_ACTIVE_KEY", status="QUEUED", payload={}, active_key=first.active_key))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        # Once the job is no longer active, the same request creates a new one.
        current=db.get(QueuedJob,first.id)
        job_queue.cancel(db,current,reference=job_queue.job_reference(current))
        again, again_created = job_queue.enqueue(db, "TEST_ACTIVE_KEY", payload={"a": 1, "b": 2}, requested_by=None, file_id=7)
        assert again_created and again.id != first.id


@job_queue.handler("TEST_LONG_RUNNING")
def _long_running(db, job, context):
    time.sleep(job.payload["seconds"])  # longer than the lease, without any checkpoint
    other = sessionmaker(bind=db.get_bind())()
    try:
        intruder = job_queue._claim(other, "intruder", job_id=job.id, lease_seconds=job.payload["lease"])
        return {"intruder_claimed": intruder is not None}
    finally:
        other.close()


def test_a_long_job_keeps_its_lease_and_is_not_run_twice(file_engine, monkeypatch):
    Session = sessionmaker(bind=file_engine)
    with Session() as db:
        job, _ = job_queue.enqueue(db, "TEST_LONG_RUNNING", payload={"seconds": 1.6, "lease": 1}, requested_by=None)
        claimed = job_queue._claim(db, "worker-a", job_id=job.id, lease_seconds=1)
        finished=job_queue.run_claimed(db,claimed,"worker-a",lease_seconds=1,execution_claim=job_queue.claim_identity(claimed))
        assert finished.status == "SUCCEEDED" and finished.attempts == 1
        assert finished.result_ref == {"intruder_claimed": False}, "the renewed lease kept another worker from reclaiming it"
        # Control: without renewal the same job is taken over by another worker while it is still computing.
        monkeypatch.setattr(job_queue._LeaseKeeper, "start", lambda self: None)
        monkeypatch.setattr(job_queue._LeaseKeeper, "stop", lambda self: None)
        control, _ = job_queue.enqueue(db, "TEST_LONG_RUNNING", payload={"seconds": 1.6, "lease": 1, "control": True}, requested_by=None)
        claimed = job_queue._claim(db, "worker-a", job_id=control.id, lease_seconds=1)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,claimed,"worker-a",lease_seconds=1,execution_claim=job_queue.claim_identity(claimed))
        db.refresh(claimed)
        unrenewed=claimed
        assert unrenewed.lease_owner == "intruder" and unrenewed.attempts == 2 and unrenewed.result_ref is None


@job_queue.handler("TEST_LEASE_TAKEN")
def _lease_taken(db, job, context):
    db.execute(text("UPDATE queued_jobs SET lease_owner = 'worker-b' WHERE id = :id"), {"id": job.id})
    db.commit()
    context.progress(50, "after the lease moved")
    return {"recorded_by": "worker-a"}


def test_a_worker_that_lost_its_lease_does_not_record_an_outcome(file_engine):
    Session = sessionmaker(bind=file_engine)
    with Session() as db:
        job, _ = job_queue.enqueue(db, "TEST_LEASE_TAKEN", payload={}, requested_by=None)
        claimed = job_queue._claim(db, "worker-a", job_id=job.id)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,claimed,"worker-a",execution_claim=job_queue.claim_identity(claimed))
        db.refresh(claimed)
        result=claimed
        assert result.status == "RUNNING" and result.lease_owner == "worker-b" and result.result_ref is None


@job_queue.handler("TEST_REQUIRES_REQUESTER")
def _requires_requester(db, job, context):
    job_handlers._authorized_requester(db, job)
    return {"computed": True}


def test_a_refusal_at_execution_is_recorded_on_the_job(file_engine):
    Session = sessionmaker(bind=file_engine)
    with Session() as db:
        # A case-bound job whose requesting account was removed (requested_by_id was set to NULL by the foreign key).
        job, _ = job_queue.enqueue(db, "TEST_REQUIRES_REQUESTER", payload={}, requested_by=None, case_id=1)
        finished = job_queue.process_next(db, "worker-a")
        assert finished.id == job.id and finished.status == "FAILED" and finished.result_ref is None
        assert finished.last_error == "JOB_HANDLER_FAILED" and finished.attempts == 1
        assert job_queue.process_next(db, "synthetic-no-replay") is None


def test_a_cancelled_job_whose_worker_died_is_not_run_again(db_session, test_users):
    job, _ = job_queue.enqueue(db_session, "TEST_ACTIVE_KEY", payload={"x": 1}, requested_by=test_users["admin"])
    claimed = job_queue._claim(db_session, "dying-worker", job_id=job.id)
    job_queue.cancel(db_session,claimed,reference=job_queue.job_reference(claimed))
    claimed.lease_expires_at = job_queue.now() - timedelta(seconds=1)
    db_session.commit()
    assert job_queue._claim(db_session, "next-worker", job_id=job.id) is None
    db_session.refresh(job)
    assert job.status == "CANCELLED" and job.attempts == 1


def test_the_active_job_migration_adds_the_index_to_an_existing_database(tmp_path):
    from app.migrations import run_migrations

    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as connection:  # a queue table as created before 2026-11-16, with one finished and one queued job
        connection.execute(text("CREATE TABLE queued_jobs (id INTEGER PRIMARY KEY, kind VARCHAR(48), status VARCHAR(16), payload JSON)"))
        connection.execute(text("INSERT INTO queued_jobs (kind, status, payload) VALUES ('A', 'SUCCEEDED', '{}'), ('A', 'QUEUED', '{}')"))
    assert "2026_11_16_001_queued_job_active_key" in run_migrations(engine)
    indexes = {index["name"]: index for index in inspect(engine).get_indexes("queued_jobs")}
    assert indexes["uq_queued_jobs_active_key"]["unique"]
    with engine.begin() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM queued_jobs WHERE active_key IS NULL")).scalar_one() == 2  # rows kept
        connection.execute(text("INSERT INTO queued_jobs (kind, status, payload, active_key) VALUES ('A', 'SUCCEEDED', '{}', 'k'), ('A', 'QUEUED', '{}', 'k')"))
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(text("INSERT INTO queued_jobs (kind, status, payload, active_key) VALUES ('A', 'RUNNING', '{}', 'k')"))
    assert run_migrations(engine) == []
    engine.dispose()


def test_inference_uses_one_thread_by_default_in_every_executing_thread(monkeypatch):
    import torch

    previous = torch.get_num_threads()
    try:
        monkeypatch.delenv("MEDTWIN_TORCH_THREADS", raising=False)
        seen = []
        worker = threading.Thread(target=lambda: seen.append(torch_runtime.apply()))
        worker.start()
        worker.join()
        assert seen == [1]
        monkeypatch.setenv("MEDTWIN_TORCH_THREADS", "3")
        assert torch_runtime.apply() == 3
        for raw, expected in (("0", None), ("2", 2), ("-4", 1), ("many", 1), ("", 1)):
            monkeypatch.setenv("MEDTWIN_TORCH_THREADS", raw)
            assert torch_runtime.configured_threads() == expected
    finally:
        torch.set_num_threads(previous)
