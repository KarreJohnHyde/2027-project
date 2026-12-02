"""Original synthetic metadata controls never authorize clinical or cohort activation."""
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.services.longitudinal_intake import Intake, preflight, readiness, synthetic_template
from tests.conftest import get_auth_headers


def test_synthetic_intake_validates_without_activating_cohort():
    result = preflight(Intake.model_validate(synthetic_template()))
    assert result["metadata_checks_passed"] and result["patients"] == 3 and result["examinations"] == 9
    assert result["status"] == "LONGITUDINAL_DATASET_UNAVAILABLE"
    assert result["training_authorized"] is result["learned_forecasting_available"] is result["patient_specific_mapping_activated"] is False
    assert not result["stored"] and not result["sources_opened"]


@pytest.mark.parametrize("change,expected", [
    ("link", "PATIENT_LINKAGE_UNVERIFIED"), ("date", "DISTINCT_CHRONOLOGICAL_EXAMINATIONS_REQUIRED"),
    ("duplicate_source", "DUPLICATE_SOURCE_OR_PATIENT_LEAKAGE"),
    ("annotation_hash", "ANNOTATION_SOURCE_HASH_MISMATCH"),
    ("target_hash", "ANNOTATION_TARGET_SOURCE_UNVERIFIED"),
    ("self_review", "INDEPENDENT_ANNOTATION_REVIEW_REQUIRED"),
    ("reuse", "HELD_OUT_LANDMARK_REUSES_FITTING_COORDINATE"),
    ("geometry", "SCAN_GEOMETRY_INVALID"), ("outside", "ANNOTATION_OUTSIDE_SOURCE"),
])
def test_invalid_identity_dates_geometry_and_annotation_are_actionable(change, expected):
    payload = synthetic_template(); exams = payload["patients"][0]["examinations"]; exam = exams[0]
    if change == "link": exam["patient_link_id"] = "ANOTHER-PERSON"
    if change == "date": exams[1]["observed_at"] = exam["observed_at"]
    if change == "duplicate_source": exams[1]["source_sha256"] = exam["source_sha256"]
    if change == "annotation_hash": exam["annotation"]["source_sha256"] = "a" * 64
    if change == "target_hash": exam["annotation"]["target_source_sha256"] = "a" * 64
    if change == "self_review": exam["annotation"]["reviewer_id"] = exam["annotation"]["author_id"]
    if change == "reuse": exam["annotation"]["held_source"][0] = exam["annotation"]["fit_source"][0]
    if change == "geometry": exam["affine_voxel_to_world_mm"] = [[0.] * 4] * 4
    if change == "outside": exam["annotation"]["held_source"][0] = [999., 999., 999.]
    result = preflight(Intake.model_validate(payload))
    assert not result["metadata_checks_passed"]
    assert expected in {issue["code"] for issue in result["issues"]}
    assert not result["training_authorized"]


def test_patient_partitions_and_dates_cannot_be_invented():
    payload = synthetic_template()
    payload["patients"].append({**deepcopy(payload["patients"][0]), "split": "test"})
    assert "PATIENT_SPLIT_LEAKAGE_OR_DUPLICATE" in {i["code"] for i in preflight(Intake.model_validate(payload))["issues"]}
    payload = synthetic_template(); payload["patients"][0]["examinations"][0]["observed_at"] = "2020-01-01"
    with pytest.raises(ValidationError, match="TIMEZONE_REQUIRED"): Intake.model_validate(payload)


def test_authenticated_metadata_preflight_does_not_activate_declared_real_data(client, test_users):
    url = "/api/v1/research/longitudinal-preflight"
    assert client.get("/api/v1/research/longitudinal-readiness").status_code == 401
    headers = get_auth_headers(test_users["clinician_a"])
    assert client.get("/api/v1/research/longitudinal-readiness", headers=headers).json() == readiness()
    template = client.get("/api/v1/research/longitudinal-template", headers=headers).json()
    template["evidence_kind"] = "DECLARED_DEIDENTIFIED_RESEARCH"
    template["permitted_usage_scope"] = "RESEARCH_TRAINING"
    response = client.post(url, json=template, headers=headers)
    assert response.status_code == 200 and response.json()["metadata_checks_passed"]
    assert response.json()["status"] == "LONGITUDINAL_DATASET_UNAVAILABLE"
    assert not response.json()["training_authorized"]
