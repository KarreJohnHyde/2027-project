"""Fictional sensitive sentinels must never reach persisted job diagnostics."""
import pytest
from sqlalchemy.orm import Session

from app.database import Base, build_engine
from app.services import job_queue


@pytest.mark.parametrize("phase", ["handler", "completion", "retry", "exhausted"])
def test_failure_boundaries_never_persist_raw_exception_text(tmp_path, monkeypatch, caplog, phase):
    engine = build_engine(f"sqlite:///{(tmp_path/'private-errors.db').as_posix()}")
    Base.metadata.create_all(engine)
    # Admission is tested elsewhere; this test requires the handler to execute.
    monkeypatch.setattr(job_queue.memory_admission, "check", lambda: {"allowed": True, "enabled": False})
    sensitive = "FICTIONAL_PRIVATE_SENTINEL:/private/source:key-material"
    def fail(*_):
        if phase == "completion":
            return {"invalid": {sensitive}}
        if phase in {"retry", "exhausted"}:
            raise job_queue.RetryableJobError(sensitive)
        raise RuntimeError(sensitive)
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_PRIVATE_ERROR", fail)
    try:
        with Session(engine) as db:
            job_queue.enqueue(db, "SYNTHETIC_PRIVATE_ERROR", payload={}, requested_by=None,
                              max_attempts=1 if phase == "exhausted" else 2)
            row = job_queue.process_next(db, "synthetic-private-error", ["SYNTHETIC_PRIVATE_ERROR"])
            expected = {"handler": "JOB_HANDLER_FAILED", "completion": "JOB_COMPLETION_FAILED",
                        "retry": "JOB_RETRY_REQUESTED", "exhausted": "JOB_RETRIES_EXHAUSTED"}[phase]
            assert row.last_error == expected
            assert sensitive not in str(job_queue.serialize(row)) + caplog.text
            assert row.status == ("QUEUED" if phase == "retry" else "FAILED")
    finally:
        engine.dispose()


def test_failure_result_ref_accepts_only_positive_int_run_id_and_fixed_status(tmp_path, monkeypatch):
    for bad_id in (True, False, "77", 0, -1, 1.5, None):
        with pytest.raises(ValueError):
            job_queue.attach_failure_result_ref(RuntimeError("x"), inference_run_id=bad_id, run_status="ABSTAIN")
    for bad_status in ("COMPLETED", "SUCCEEDED", "RAW_TEXT", "", None):
        with pytest.raises(ValueError):
            job_queue.attach_failure_result_ref(RuntimeError("x"), inference_run_id=77, run_status=bad_status)

    engine = build_engine(f"sqlite:///{(tmp_path/'private-ref.db').as_posix()}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(job_queue.memory_admission, "check", lambda: {"allowed": True, "enabled": False})
    sensitive = "FICTIONAL_PRIVATE_SENTINEL:/private/source:key-material"

    def fail_with_ref(*_):
        raise job_queue.attach_failure_result_ref(
            RuntimeError(sensitive), inference_run_id=77, run_status="ABSTAIN"
        )

    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_PRIVATE_REF", fail_with_ref)
    try:
        with Session(engine) as db:
            job_queue.enqueue(db, "SYNTHETIC_PRIVATE_REF", payload={}, requested_by=None, max_attempts=1)
            row = job_queue.process_next(db, "synthetic-private-ref", ["SYNTHETIC_PRIVATE_REF"])
            assert row is not None and row.status == "FAILED"
            assert row.last_error == "JOB_HANDLER_FAILED"
            assert row.result_ref == {"inference_run_id": 77, "run_status": "ABSTAIN"}
            assert sensitive not in str(job_queue.serialize(row))
    finally:
        engine.dispose()
