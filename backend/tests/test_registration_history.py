"""Synthetic geometry/history checks; no clinical registration validation."""
import copy
from concurrent.futures import ThreadPoolExecutor
import threading

import numpy as np
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session

from app.database import Base, build_engine
from app.migrations import run_migrations
from app.models.entities import (
    AnatomicalMapping, AnatomicalMappingEvaluation, Case, Finding, InferenceRun,
    ModalityType, RepresentationLevel, UploadedFile, User,
)
from app.schemas.entities import FindingResponse, RegistrationGateCheck
from app.services.registration_service import evaluate_registration_gate
from app.services.universal_evidence import build_graph
from tests.conftest import get_auth_headers
from tests.test_postgres_queue_concurrency import pg_queue  # owned random schema fixture


@pytest.fixture
def legacy(db_session, test_users):
    case = Case(pseudonymous_id="SYNTHETIC-REGISTRATION-HISTORY", created_by_id=test_users["clinician_a"].id)
    db_session.add(case); db_session.flush()
    upload = UploadedFile(case_id=case.id, filename="synthetic.txt", stored_filename="synthetic.txt",
        file_path="not-a-real-source", file_hash="a" * 64, file_size_bytes=1, mime_type="text/plain", modality=ModalityType.REPORT)
    db_session.add(upload); db_session.flush()
    run = InferenceRun(case_id=case.id, file_id=upload.id, modality=ModalityType.REPORT,
        model_name="synthetic-fixture", model_version="1", preprocessing_version="1")
    db_session.add(run); db_session.flush()
    finding = Finding(case_id=case.id, inference_run_id=run.id, modality=ModalityType.REPORT,
        category="SYNTHETIC", label="Synthetic geometry fixture", representation_level=RepresentationLevel.L2_FINDING_ASSOCIATED,
        anatomical_region="historical-liver", mapping_status="HISTORICAL_GATE_PASSED")
    db_session.add(finding); db_session.flush()
    mapping = AnatomicalMapping(finding_id=finding.id, coordinate_frame="HISTORICAL_FRAME",
        projection_metadata_valid=True, transform_matrix=np.eye(4).tolist(), held_out_landmarks_count=4,
        tre_error=0.25, tre_threshold=3, passed_gate=True, assigned_region="historical-liver", mapping_status="HISTORICAL_GATE_PASSED")
    db_session.add(mapping); db_session.commit()
    return case, finding, mapping


def _request(finding_id, offset=5):
    points = [[0, 0, 0], [20, 0, 0], [0, 20, 0], [0, 0, 20], [7, 8, 9], [4, 6, 8]]
    return {"finding_id": finding_id, "coordinate_frame": "SYNTHETIC_DECLARED_MM",
        "landmarks_source": points, "landmarks_target": [[x + offset, y + 6, z + 7] for x, y, z in points], "threshold_mm": 3}


def test_legacy_claim_is_unvalidated_in_api_and_graph_without_rewriting_storage(client, db_session, test_users, legacy):
    case, finding, mapping = legacy
    owner = get_auth_headers(test_users["clinician_a"])
    for path in (f"/api/v1/findings/{finding.id}", f"/api/v1/cases/{case.id}/findings"):
        response = client.get(path, headers=owner)
        assert response.status_code == 200
        data = response.json()[0] if isinstance(response.json(), list) else response.json()
        assert data["representation_level"] == "L1" and data["anatomical_region"] is None
        assert data["recorded_representation_level"] == "L2"
        assert data["recorded_anatomical_region"] == "historical-liver"
        assert "UNVALIDATED" in data["mapping_status"]
    dto = FindingResponse.model_validate(finding)
    assert FindingResponse.model_validate(dto).recorded_representation_level.value == "L2"
    node = next(node for node in build_graph(case, db_session)["nodes"] if node["id"] == f"finding:{finding.id}")
    assert node["details"]["representation_level"] == "L1"
    assert node["details"]["recorded_representation_level"] == "L2"
    db_session.refresh(finding); db_session.refresh(mapping)
    assert finding.representation_level == RepresentationLevel.L2_FINDING_ASSOCIATED
    assert mapping.passed_gate is True


def test_reevaluation_preserves_legacy_transform_and_every_attempt(client, db_session, test_users, legacy):
    _, finding, mapping = legacy
    owner = get_auth_headers(test_users["clinician_a"])
    mapping_id = mapping.id
    original = copy.deepcopy(mapping.transform_matrix)
    endpoint = f"/api/v1/findings/{finding.id}"
    for offset in (5, 12):
        response = client.post(endpoint + "/registration-gate", json=_request(finding.id, offset), headers=owner)
        assert response.status_code == 200, response.text
        assert response.json()["passed_gate"] is False
        assert response.json()["registration_quality_passed"] is True
        assert response.json()["evaluation_id"] > 0
    db_session.refresh(mapping)
    assert mapping.id == mapping_id and mapping.transform_matrix != original
    rows = db_session.query(AnatomicalMappingEvaluation).filter_by(finding_id=finding.id).order_by(AnatomicalMappingEvaluation.id).all()
    assert [row.action for row in rows] == ["LEGACY_SNAPSHOT", "EVALUATED", "EVALUATED"]
    assert rows[0].payload["mapping"]["transform_matrix"] == original
    assert rows[0].payload["mapping"]["passed_gate"] is True
    assert rows[0].payload["recorded_finding_level"] == "L2"
    assert rows[0].payload["recorded_finding_mapping_status"] == "HISTORICAL_GATE_PASSED"
    assert rows[0].created_by_id is None and rows[0].source_manifest_id is None
    assert rows[1].payload["mapping"]["transform_matrix"][0][3] == pytest.approx(5)
    assert rows[2].payload["mapping"]["transform_matrix"][0][3] == pytest.approx(12)
    page = client.get(endpoint + "/registration-history?limit=2", headers=owner).json()
    assert [item["id"] for item in page["evaluations"]] == [rows[2].id, rows[1].id]
    older = client.get(endpoint + f"/registration-history?limit=2&before_id={page['next_before_id']}", headers=owner).json()
    assert [item["id"] for item in older["evaluations"]] == [rows[0].id]
    assert older["next_before_id"] is None and older["clinical_mapping_enabled"] is False


@pytest.mark.private_workspace
def test_history_is_case_scoped_and_viewers_cannot_evaluate(client, test_users, legacy):
    case, finding, _ = legacy
    owner = get_auth_headers(test_users["clinician_a"])
    other = get_auth_headers(test_users["clinician_b"])
    endpoint = f"/api/v1/findings/{finding.id}"
    assert client.get(endpoint + "/registration-history", headers=other).status_code == 403
    response = client.post(f"/api/v1/cases/{case.id}/members", json={"username": "clinician_b", "role": "VIEWER"}, headers=owner)
    assert response.status_code == 201, response.text
    assert client.get(endpoint + "/registration-history", headers=other).status_code == 200
    assert client.post(endpoint + "/registration-gate", json=_request(finding.id), headers=other).status_code == 403
    assert client.get(endpoint + "/registration-history?limit=201", headers=owner).status_code == 422


def test_declared_error_statistics_have_known_values_and_no_clinical_gate():
    fit = np.array([[0, 0, 0], [20, 0, 0], [0, 20, 0], [0, 0, 20]], dtype=float)
    held = np.array([[3, 4, 5], [6, 7, 8], [9, 10, 11]], dtype=float)
    target = held + np.array([[1, 0, 0], [0, 3, 0], [0, 0, 9]])
    result = evaluate_registration_gate(np.vstack([fit, held]).tolist(), np.vstack([fit, target]).tolist(), tau_tre=5, held_out_count=3)
    assert result["tre_error"] == pytest.approx(4.333, abs=0.001)
    assert result["tre_median"] == pytest.approx(3)
    assert result["tre_p95"] == pytest.approx(8.4)
    assert result["outlier_fraction"] == pytest.approx(1/3, abs=1e-6)
    assert result["numerical_round_trip_error"] < 1e-6
    assert result["passed_gate"] is False and result["tre_unit_status"] == "DECLARED_MM_NOT_SOURCE_VERIFIED"


@pytest.mark.parametrize("change", [{"verified": True}, {"landmarks_source": [[1, 2]]}, {"threshold_mm": 0}, {"coordinate_frame": "x" * 129}])
def test_registration_request_rejects_unverified_flags_and_invalid_geometry(change):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        RegistrationGateCheck.model_validate({**_request(1), **change})


def test_registration_migration_is_additive_and_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    # Reproduce a complete pre-history schema, not a current-table-only mock.
    for table in Base.metadata.sorted_tables:
        if table.name != "anatomical_mapping_evaluations":
            table.create(engine)
    with engine.begin() as connection:
        connection.execute(User.__table__.insert().values(id=1, username="synthetic", email="synthetic@test", hashed_password="unused"))
    assert "anatomical_mapping_evaluations" not in inspect(engine).get_table_names()
    assert "2026_11_17_002_registration_history" in run_migrations(engine)
    assert "anatomical_mapping_evaluations" in inspect(engine).get_table_names()
    assert run_migrations(engine) == []
    with engine.connect() as connection:
        assert connection.execute(text("SELECT username,hashed_password FROM users WHERE id=1")).one() == ("synthetic", "unused")
    engine.dispose()


@pytest.fixture(params=["sqlite", "postgres"])
def concurrent_engine(request, tmp_path):
    if request.param == "postgres":
        yield request.getfixturevalue("pg_queue")
    else:
        engine = build_engine(f"sqlite:///{tmp_path / 'concurrent.db'}")
        Base.metadata.create_all(engine)
        try:
            yield engine
        finally:
            engine.dispose()


@pytest.mark.parametrize("with_legacy", [False, True])
def test_concurrent_evaluations_retain_both_attempts(concurrent_engine, monkeypatch, with_legacy):
    from app.routers import anatomy
    with Session(concurrent_engine) as db:
        user = User(username="synthetic", email="synthetic@test", hashed_password="unused")
        db.add(user); db.flush()
        case = Case(pseudonymous_id="SYNTHETIC-CONCURRENT", created_by_id=user.id)
        db.add(case); db.flush()
        finding = Finding(case_id=case.id, modality=ModalityType.REPORT, category="SYNTHETIC", label="Synthetic",
            representation_level=RepresentationLevel.L2_FINDING_ASSOCIATED if with_legacy else RepresentationLevel.L1_GENERIC,
            mapping_status="HISTORICAL" if with_legacy else "L1")
        db.add(finding); db.flush()
        if with_legacy:
            db.add(AnatomicalMapping(finding_id=finding.id, coordinate_frame="LEGACY", projection_metadata_valid=True,
                transform_matrix=np.eye(4).tolist(), held_out_landmarks_count=4, tre_error=0, tre_threshold=3,
                passed_gate=True, mapping_status="HISTORICAL"))
        db.commit()
        user_id, finding_id = user.id, finding.id
    barrier = threading.Barrier(2, timeout=10)
    original = anatomy.evaluate_registration_gate
    def overlap(*args, **kwargs):
        result = original(*args, **kwargs)
        barrier.wait()
        return result
    monkeypatch.setattr(anatomy, "evaluate_registration_gate", overlap)
    def evaluate(offset):
        with Session(concurrent_engine) as db:
            return anatomy.execute_registration_gate(finding_id, RegistrationGateCheck.model_validate(_request(finding_id, offset)),
                db, db.get(User, user_id))["evaluation_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        identifiers = list(pool.map(evaluate, [5, 12]))
    assert len(set(identifiers)) == 2
    with Session(concurrent_engine) as db:
        assert db.query(AnatomicalMapping).filter_by(finding_id=finding_id).count() == 1
        rows = db.query(AnatomicalMappingEvaluation).filter_by(finding_id=finding_id).all()
        evaluated = [row for row in rows if row.action == "EVALUATED"]
        assert len(evaluated) == 2
        assert sorted(round(row.payload["mapping"]["transform_matrix"][0][3]) for row in evaluated) == [5, 12]
        assert sum(row.action == "LEGACY_SNAPSHOT" for row in rows) == int(with_legacy)


def test_postgres_registration_migration_preserves_rows_and_widens_frames(pg_queue):
    AnatomicalMappingEvaluation.__table__.drop(pg_queue)
    with pg_queue.begin() as connection:
        connection.execute(text("ALTER TABLE anatomical_mappings ALTER COLUMN coordinate_frame TYPE VARCHAR(64)"))
        connection.execute(User.__table__.insert().values(id=1, username="synthetic", email="synthetic@test", hashed_password="unused"))
    assert "2026_11_17_002_registration_history" in run_migrations(pg_queue)
    assert run_migrations(pg_queue) == []
    with pg_queue.connect() as connection:
        assert connection.execute(text("SELECT username,hashed_password FROM users WHERE id=1")).one() == ("synthetic", "unused")
        assert connection.execute(text("SELECT character_maximum_length FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='anatomical_mappings' AND column_name='coordinate_frame'")).scalar_one() == 128
        assert connection.execute(text("SELECT COUNT(*) FROM anatomical_mapping_evaluations")).scalar_one() == 0


@pytest.mark.parametrize("level", [RepresentationLevel.L2_FINDING_ASSOCIATED, RepresentationLevel.L3_PATIENT_SPECIFIC])
def test_orphan_legacy_finding_fields_are_preserved_before_reevaluation(client, db_session, test_users, legacy, level):
    _, finding, mapping = legacy
    db_session.delete(mapping)
    finding.representation_level = level
    finding.tre_score, finding.tre_threshold = 1.25, 4.5
    db_session.commit()
    owner = get_auth_headers(test_users["clinician_a"])
    projected = client.get(f"/api/v1/findings/{finding.id}", headers=owner).json()
    assert projected["tre_score"] is None and projected["tre_threshold"] is None
    assert projected["recorded_tre_score"] == 1.25 and projected["recorded_tre_threshold"] == 4.5
    response = client.post(f"/api/v1/findings/{finding.id}/registration-gate", json=_request(finding.id), headers=owner)
    assert response.status_code == 200, response.text
    row = db_session.query(AnatomicalMappingEvaluation).filter_by(finding_id=finding.id, action="LEGACY_SNAPSHOT").one()
    assert row.payload["mapping"] is None
    assert row.payload["recorded_finding_level"] == level.value
    assert row.payload["recorded_finding_region"] == "historical-liver"
    assert row.payload["recorded_finding_mapping_status"] == "HISTORICAL_GATE_PASSED"
    assert row.payload["recorded_finding_tre_score"] == 1.25
    assert row.payload["recorded_finding_tre_threshold"] == 4.5


def test_huge_coordinates_refuse_before_any_mapping_write(client, db_session, test_users, legacy):
    from app.routers.anatomy import LandmarkPair
    from pydantic import ValidationError
    _, finding, mapping = legacy
    owner = get_auth_headers(test_users["clinician_a"])
    request = _request(finding.id)
    request["landmarks_source"][0][0] = 1e200
    assert client.post(f"/api/v1/findings/{finding.id}/registration-gate", json=request, headers=owner).status_code == 422
    with pytest.raises(ValidationError):
        LandmarkPair.model_validate({"source": [1e200, 0, 0], "target": [0, 0, 0]})
    result = evaluate_registration_gate(request["landmarks_source"], request["landmarks_target"])
    assert result["transform_matrix"] is None and result["tre_error"] is None
    assert "MAGNITUDE" in result["mapping_status"]
    assert db_session.query(AnatomicalMappingEvaluation).filter_by(finding_id=finding.id).count() == 0
    db_session.refresh(mapping)
    assert mapping.passed_gate is True


@pytest.mark.parametrize("fault", ["transform", "error"])
def test_nonfinite_solver_results_cannot_poison_stored_or_api_values(client, db_session, test_users, legacy, monkeypatch, fault):
    from app.services import registration_service
    _, finding, _ = legacy
    if fault == "transform":
        monkeypatch.setattr(registration_service, "fit_rigid_transform_arun", lambda *_: (np.full((3, 3), np.nan), np.zeros(3)))
    else:
        monkeypatch.setattr(registration_service, "compute_target_registration_error", lambda *_: (float("inf"), float("inf")))
    owner = get_auth_headers(test_users["clinician_a"])
    response = client.post(f"/api/v1/findings/{finding.id}/registration-gate", json=_request(finding.id), headers=owner)
    assert response.status_code == 200, response.text
    assert response.json()["transform_matrix"] is None and response.json()["tre_error"] is None
    assert "NONFINITE_REGISTRATION" in response.json()["mapping_status"]
    db_session.refresh(finding)
    assert finding.tre_score is None
    assert client.get(f"/api/v1/findings/{finding.id}", headers=owner).status_code == 200


@pytest.mark.parametrize("threshold", ["NaN", "Infinity", "-Infinity", "0", "51"])
def test_synthetic_fixture_threshold_is_rejected_before_audit_write(client, db_session, test_users, threshold):
    from app.models.entities import AuditEvent
    before = db_session.query(AuditEvent).count()
    response = client.post("/api/v1/anatomy/evaluate-registration", content='{"tau_tre_threshold":' + threshold + '}',
        headers={**get_auth_headers(test_users["clinician_a"]), "Content-Type": "application/json"})
    assert response.status_code == 422
    assert db_session.query(AuditEvent).count() == before
