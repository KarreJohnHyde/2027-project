"""Future values stay unavailable even with enough reviewed historical data."""
import pytest

from app.models.entities import EvidenceStatus, ForecastRecord
from tests.conftest import get_auth_headers
from tests.test_heterogeneous_evidence import add_measurements, case_and_upload


@pytest.mark.parametrize("method,count", [("persistence", 3), ("linear", 5)])
def test_api_retains_backtests_but_refuses_unvalidated_future_values(client, db_session, test_users, tmp_path, method, count):
    user = test_users["clinician_a"]
    case, upload, finding = case_and_upload(db_session, user, tmp_path)
    add_measurements(db_session, case, upload, finding, user, count)
    response = client.post(f"/api/v1/cases/{case.id}/forecast", headers=get_auth_headers(user), json={
        "case_id": case.id, "target_metric": "synthetic_metric", "unit": "mm", "horizon_days": 30,
        "method": method, "same_patient_confirmed": True})
    assert response.status_code == 200
    result = response.json()
    assert result["eligibility_status"] == "NOT_ELIGIBLE"
    assert result["predicted_value"] is result["baseline_linear"] is result["baseline_persistence"] is None
    assert result["baseline_analysis"]["forecast_date"] is None
    assert result["baseline_analysis"]["backtest"]["independent_cohort"] is False
    assert len(result["baseline_analysis"]["backtest"]["folds"]) >= 2


def test_history_withholds_legacy_future_estimate_without_rewriting_record(client, db_session, test_users):
    user = test_users["clinician_a"]
    headers = get_auth_headers(user)
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-FORECAST-HISTORY"}).json()["id"]
    old = ForecastRecord(case_id=case_id, target_metric="synthetic_metric", unit="mm", horizon_days=30,
                         observations_count=5, predicted_value=123.4, baseline_linear=123.4,
                         eligibility_status=EvidenceStatus.COMPLETED,
                         baseline_analysis={"status": "RESEARCH_PROTOTYPE", "forecast_date": "2027-01-01"})
    db_session.add(old)
    db_session.commit()
    result = client.get(f"/api/v1/cases/{case_id}/forecast-history", headers=headers)
    assert result.status_code == 200
    projected = result.json()[0]
    assert projected["predicted_value"] is None
    assert projected["baseline_analysis"]["forecast_date"] is None
    assert projected["baseline_analysis"]["historical_prediction_withheld"] is True
    db_session.refresh(old)
    assert old.predicted_value == old.baseline_linear == 123.4
    assert old.baseline_analysis["forecast_date"] == "2027-01-01"


def test_prognosis_uses_active_organ_scoped_sources(client, db_session, test_users):
    from datetime import datetime
    from app.models.entities import HumanReview, MedicalMeasurement, UploadedFile
    from tests.test_medtwin2_capabilities import _dicom_bytes

    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "QA-ORGAN-SCOPE"}).json()["id"]
    base = f"/api/v1/cases/{case_id}"
    exam_id = client.post(f"{base}/examinations", headers=headers, json={"exam_date": "2026-02-02T00:00:00", "modality": "IMAGE"}).json()["id"]

    def upload(name, content, mime):
        response = client.post(f"{base}/uploads", headers=headers, files={"file": (name, content, mime)},
                               data={"deidentified": "true", "examination_id": str(exam_id)})
        assert response.status_code == 201
        return response.json()["id"]

    image_id = upload("frame.dcm", _dicom_bytes(), "application/dicom")
    report_id = upload("report.txt", b"Report date: 2026-02-02\nCreatinine 1.3 mg/dL.", "text/plain")
    assert client.post(f"/api/v1/uploads/{report_id}/analysis-jobs", headers=headers).status_code == 201

    def evaluate(organ):
        response = client.post("/api/v1/prognosis/evaluate", headers=headers, json={"case_id": case_id, "organ_system": organ})
        assert response.status_code == 200
        body = response.json()
        assert body["scenarios"]["A"]["forecast"] is None
        return body

    lungs = evaluate("lungs")
    assert lungs["observed"]["status"] == "OBSERVED"
    assert [(s["upload_id"], s["association_basis"]) for s in lungs["observed"]["imaging_studies"]] == [(image_id, "DICOM_BODY_PART")]
    assert not evaluate("kidneys")["observed"]["imaging_studies"]
    assert evaluate("kidneys")["status"] == "OBSERVED_EVIDENCE_ONLY"
    measurement = db_session.query(MedicalMeasurement).filter_by(case_id=case_id, source_file_id=report_id).one()
    db_session.add(HumanReview(finding_id=measurement.finding_id, reviewer_id=test_users["clinician_a"].id, review_status="REJECTED"))
    db_session.commit()
    assert evaluate("kidneys")["status"] == "INSUFFICIENT_EVIDENCE"
    assert len(evaluate("hybrid")["observed"]["imaging_studies"]) == 1
    db_session.get(UploadedFile, image_id).withdrawn_at = datetime(2026, 3, 1)
    db_session.commit()
    assert not evaluate("hybrid")["observed"]["imaging_studies"]


def test_forecast_data_gate_requires_distinct_dates_and_current_exact_values(client, db_session, test_users):
    from datetime import datetime
    from app.models.entities import LabInvestigationReport, UploadedFile

    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "QA-FORECAST-SCOPE"}).json()["id"]
    base = f"/api/v1/cases/{case_id}"
    source = client.post(f"{base}/uploads", headers=headers, data={"deidentified": "true"},
                         files={"file": ("empty.txt", b"Synthetic software fixture", "text/plain")}).json()
    reports = []
    for hour in (8, 10, 12):
        report = LabInvestigationReport(case_id=case_id, lab_name="QA", report_title="Fixture", sample_type="serum",
            collection_time=f"2026-01-01T{hour:02}:00:00Z", test_results_json={"source_file_id": source["id"],
                "collection_date": "2026-01-01", "laboratory_method": "fixture method",
                "results": [{"code": "CREAT", "test_name": "Creatinine", "result_value": 1.1, "unit": "mg/dL"},
                            {"code": "CREAT", "result_operator": "<", "result_value": .1, "unit": "mg/dL"}]})
        reports.append(report)
        db_session.add(report)
    db_session.commit()

    def forecast():
        response = client.get(f"{base}/forecast", headers=headers, params={"target_metric": "CREAT", "unit": "mg/dL"})
        assert response.status_code == 200
        return response.json()

    result = forecast()
    assert result["observations_count"] == 3 and "distinct collection dates" in result["ineligibility_reason"]
    reports[1].collection_time, reports[2].collection_time = "2026-02-01", "2026-03-01"
    db_session.commit()
    assert forecast()["data_eligibility"] == "SUFFICIENT_OBSERVATIONS"
    reports[2].test_results_json = {**reports[2].test_results_json, "laboratory_method": "different method"}
    db_session.commit()
    assert "laboratory method differs" in forecast()["ineligibility_reason"]
    db_session.get(UploadedFile, source["id"]).withdrawn_at = datetime(2026, 4, 1)
    db_session.commit()
    assert not forecast()["chronological_series"]
    series = client.get(f"{base}/biomarker-trends", headers=headers).json()["series"]
    assert not series[0]["points"]
    assert {row["reason"] for row in series[0]["excluded"]} == {"TRANSCRIPTION_SOURCE_INACTIVE"}


def test_distinct_lesions_do_not_form_one_organ_trajectory(db_session, test_users, tmp_path):
    from app.models.entities import MedicalMeasurement
    from app.services.prognosis_registry import evaluate_scenarios

    user = test_users["clinician_a"]
    case, upload, finding = case_and_upload(db_session, user, tmp_path)
    add_measurements(db_session, case, upload, finding, user, 3)
    rows = db_session.query(MedicalMeasurement).filter_by(case_id=case.id).order_by(MedicalMeasurement.id).all()
    for row, organ in zip(rows, ("brain", "lungs", None)):
        row.name, row.anatomy_system = "lesion_size", organ
    db_session.commit()
    def observed(organ):
        return evaluate_scenarios(db_session, case.id, organ, None, 30)["observed"]["biomarker_series"][0]

    assert [point["measurement_id"] for point in observed("brain")["points"]] == [rows[0].id]
    assert [point["measurement_id"] for point in observed("lungs")["points"]] == [rows[1].id]
    assert observed("hybrid")["analysis"]["blockers"] == ["LESION_IDENTITY_NOT_ESTABLISHED"]
