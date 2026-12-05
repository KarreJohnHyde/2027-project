"""Lists ordered newest first stay in a fixed order when two records share a timestamp.

created_at comes from the system clock, and on Windows two quick writes can get the same value. The newer record
(higher id) must still come first. All records are synthetic and carry no patient or model data.
Same-date examinations are covered on live PostgreSQL in test_postgres_examination_order.py.
"""
from datetime import datetime

from app.models.entities import AnatomyRegistrationReview, EvaluationRun, InferenceRun, ModalityType, PrognosisEvaluation
from app.services.analytics_service import model_charts
from tests.conftest import get_auth_headers

SAME_TIME = datetime(2026, 1, 1, 12, 0, 0)


def _runs(db_session, user_id, label):
    rows = [EvaluationRun(task_type="classification", dataset_label=label, input_filename=f"{label}-{n}.csv", input_sha256=f"{n}" * 64,
                          n_samples=4, config={}, metrics={}, created_by_id=user_id, created_at=SAME_TIME) for n in (1, 2)]
    db_session.add_all(rows)
    db_session.flush()
    return [row.id for row in rows]


def test_evaluation_runs_list_puts_the_newer_of_two_tied_runs_first(client, test_users, db_session):
    user = test_users["clinician_a"]
    older, newer = _runs(db_session, user.id, "SYNTHETIC-TIE-LIST")
    listed = [run["run_id"] for run in client.get("/api/v1/evaluation/runs", headers=get_auth_headers(user)).json()]
    assert listed.index(newer) < listed.index(older)


def test_model_charts_put_the_newer_of_two_tied_runs_first(test_users, db_session):
    older, newer = _runs(db_session, test_users["clinician_a"].id, "SYNTHETIC-TIE-CHART")
    rows = next(item for item in model_charts(db_session) if item["id"] == "evaluation_runs")["data"]
    listed = [row["run_id"] for row in rows]
    assert listed.index(newer) < listed.index(older)


def test_prognosis_history_puts_the_newer_of_two_tied_evaluations_first(client, test_users, db_session):
    user = test_users["clinician_a"]
    headers = get_auth_headers(user)
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-PROGNOSIS-TIE"}).json()["id"]
    rows = [PrognosisEvaluation(case_id=case_id, organ_system="kidneys", horizon_days=365, status="NOT_VALIDATED", result={},
                                requested_by_id=user.id, created_at=SAME_TIME) for _ in (1, 2)]
    db_session.add_all(rows)
    db_session.flush()
    listed = [row["id"] for row in client.get(f"/api/v1/cases/{case_id}/prognosis-evaluations", headers=headers).json()]
    assert listed == [rows[1].id, rows[0].id]


def test_registration_reviews_put_the_newer_of_two_tied_reviews_first(client, test_users, db_session):
    user = test_users["clinician_a"]
    rows = [AnatomyRegistrationReview(layer_id="synthetic-tie-layer", variant_id="synthetic", target_frame="synthetic", method="synthetic",
                                      transform={}, decision="NEEDS_LANDMARKS", reviewer_id=user.id, created_at=SAME_TIME) for _ in (1, 2)]
    db_session.add_all(rows)
    db_session.flush()
    listed = client.get("/api/v1/anatomy/registration-reviews", params={"layer_id": "synthetic-tie-layer"}, headers=get_auth_headers(user)).json()
    assert [row["id"] for row in listed] == [rows[1].id, rows[0].id]


def test_analysis_jobs_list_puts_the_newer_of_two_tied_jobs_first(client, test_users, db_session):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-JOBS-TIE"}).json()["id"]
    upload = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": ("synthetic.txt", b"Synthetic text.", "text/plain")},
                         data={"deidentified": "true", "is_associated": "true"}, headers=headers)
    assert upload.status_code == 201, upload.text
    rows = [InferenceRun(case_id=case_id, file_id=upload.json()["id"], modality=ModalityType.REPORT, model_name="synthetic", model_version="0",
                         preprocessing_version="0", started_at=SAME_TIME) for _ in (1, 2)]
    db_session.add_all(rows)
    db_session.flush()
    listed = [job["id"] for job in client.get(f"/api/v1/cases/{case_id}/analysis-jobs", headers=headers).json()]
    assert listed[:2] == [rows[1].id, rows[0].id]
