"""META-10 forecasting supervisor: every unsupported or unsafe request abstains with a reason. Synthetic data only;
these tests establish software behaviour, not forecasting accuracy."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services.forecast_supervisor import (ForecastModel, Observation, SupervisionRequest, check_survival_estimates,
                                              supervise, supervise_survival)
from tests.conftest import get_auth_headers

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
INDEX = datetime(2026, 6, 1, tzinfo=timezone.utc)


def obs(day, value, *, patient="case:1", organ="kidney", endpoint="egfr", unit="mL/min/1.73m2", source=None):
    return Observation(patient, organ, endpoint, unit, value, T0 + timedelta(days=day), source or f"s{day}-{value}")


def req(kind, *, horizon=None, model=None, index=INDEX, unit="mL/min/1.73m2", organ="kidney", endpoint="egfr"):
    return SupervisionRequest("case:1", 1, organ, endpoint, unit, kind, index, horizon, model)


HISTORY = [obs(0, 60.0), obs(30, 58.0), obs(60, 55.0), obs(90, 54.0)]
MODEL = ForecastModel("synthetic-egfr", "0.0-test", "egfr", (180,), (10.0, 120.0), "synthetic-evidence", 0.9)


def good_predictor(model, history, horizon):
    return {"value": 50.0, "interval_low": 44.0, "interval_high": 56.0, "interval_level": 0.9, "unit": "mL/min/1.73m2"}


def test_observed_history_and_the_descriptive_trend_are_returned_and_labelled():
    history = supervise(req("OBSERVED_HISTORY"), HISTORY)
    assert history["output_kind"] == "OBSERVED_HISTORY" and len(history["observed_history"]) == 4
    assert history["prediction"] is None and history["stored"] is False
    trend = supervise(req("MEASURED_TREND"), HISTORY)
    assert trend["output_kind"] == "MEASURED_TREND" and "not a prediction" in trend["display_label"]
    assert trend["trend"]["absolute_change"] == -6.0 and trend["trend"]["span_days"] == 90
    assert "last_value" in trend["trend"] and "forecast" not in {k.lower() for k in trend["trend"]}


@pytest.mark.parametrize("kind,expected", [
    ("MODEL_PREDICTION", "MODEL_UNAVAILABLE"),
    ("RESEARCH_ESTIMATE", "BASELINE_NOT_EVALUATED_AT_THIS_HORIZON"),
    ("RESEARCH_SIMULATION", "NO_REGISTERED_SIMULATION"),
])
def test_nothing_forward_looking_is_registered_today_so_every_forward_request_abstains(kind, expected):
    result = supervise(req(kind, horizon=180, model="anything"), HISTORY)
    assert result["output_kind"] == "UNAVAILABLE" and result["reasons"] == [expected]
    assert result["display_label"] == "Unsupported forecast" and result["prediction"] is None


def test_observations_after_the_index_date_never_enter_the_inputs():
    result = supervise(req("OBSERVED_HISTORY", index=T0 + timedelta(days=45)), HISTORY)
    assert [h["value"] for h in result["observed_history"]] == [60.0, 58.0]
    assert result["checks"]["excluded_after_index"] == 2


@pytest.mark.parametrize("bad,reason", [
    (obs(10, 59.0, patient="case:2"), "WRONG_PATIENT_EVIDENCE"),
    (obs(10, 59.0, organ="liver"), "WRONG_ORGAN_EVIDENCE"),
    (obs(10, 59.0, endpoint="creatinine"), "WRONG_ENDPOINT_EVIDENCE"),
    (obs(10, 1.1, unit="mg/dL"), "INCOMPATIBLE_UNIT: mg/dL"),
    (obs(10, 900.0), "VALUE_OUTSIDE_ENDPOINT_PLAUSIBILITY_BOUNDS"),
    (obs(10, float("nan")), "NON_FINITE_OR_NON_NUMERIC_VALUE"),
    (Observation("case:1", "kidney", "egfr", "mL/min/1.73m2", 59.0, datetime(2026, 1, 11), "naive"),
     "OBSERVATION_TIMESTAMP_INVALID_OR_WITHOUT_TIMEZONE"),
    (obs(30, 99.0), "CONFLICTING_VALUES_AT_THE_SAME_TIME"),
    (obs(30, 40.0, source="s30-58.0"), "CONFLICTING_DUPLICATE_SOURCE"),
])
def test_unsafe_evidence_refuses_the_whole_request_rather_than_being_mixed_in(bad, reason):
    result = supervise(req("OBSERVED_HISTORY"), HISTORY + [bad])
    assert result["output_kind"] == "UNAVAILABLE" and reason in result["reasons"]
    assert result["observed_history"] == []


def test_identical_duplicates_are_collapsed_not_double_counted():
    result = supervise(req("OBSERVED_HISTORY"), HISTORY + [HISTORY[1]])
    assert result["output_kind"] == "OBSERVED_HISTORY" and len(result["observed_history"]) == 4
    assert result["checks"]["identical_duplicates_collapsed"] == 1


@pytest.mark.parametrize("request_kwargs,reason", [
    ({"endpoint": "unknown"}, "ENDPOINT_NOT_REGISTERED"),
    ({"unit": "mg/dL"}, "REQUEST_UNIT_NOT_ENDPOINT_UNIT"),
    ({"organ": "heart"}, "REQUEST_ORGAN_DOES_NOT_MATCH_ENDPOINT"),
    ({"index": datetime(2026, 6, 1)}, "INDEX_DATE_INVALID_OR_WITHOUT_TIMEZONE"),
    ({"index": datetime.now(timezone.utc) + timedelta(days=30)}, "INDEX_DATE_IN_THE_FUTURE"),
])
def test_request_level_checks(request_kwargs, reason):
    assert reason in supervise(req("OBSERVED_HISTORY", **request_kwargs), HISTORY)["reasons"]


def test_too_little_history_is_reported_as_insufficient_evidence():
    one = supervise(req("MEASURED_TREND"), HISTORY[:1])
    assert one["reasons"] == ["INSUFFICIENT_HISTORY"] and one["display_label"] == "Insufficient evidence"
    two = supervise(req("MODEL_PREDICTION", horizon=180, model="synthetic-egfr"), HISTORY[:2], models={"synthetic-egfr": MODEL})
    assert two["reasons"] == ["INSUFFICIENT_HISTORY: 2 of 3"] and two["display_label"] == "Insufficient evidence"


def test_a_registered_model_runs_only_inside_its_horizon_and_domain_and_with_a_valid_interval():
    models = {"synthetic-egfr": MODEL}
    ok = supervise(req("MODEL_PREDICTION", horizon=180, model="synthetic-egfr"), HISTORY, models=models,
                   predictor=good_predictor)
    assert ok["output_kind"] == "MODEL_PREDICTION" and ok["prediction"]["interval_low"] == 44.0
    assert ok["prediction"]["model_version"] == "0.0-test"
    assert ok["prediction"]["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"
    # Never extrapolated past the evaluated horizon.
    assert supervise(req("MODEL_PREDICTION", horizon=365, model="synthetic-egfr"), HISTORY, models=models,
                     predictor=good_predictor)["reasons"] == ["HORIZON_NOT_EVALUATED"]
    # Input outside the model's development domain.
    low = HISTORY + [obs(100, 8.0)]
    assert supervise(req("MODEL_PREDICTION", horizon=180, model="synthetic-egfr"), low, models=models,
                     predictor=good_predictor)["reasons"] == ["INPUT_OUTSIDE_MODEL_DEVELOPMENT_DOMAIN"]
    # Output checks: missing uncertainty, interval not containing the point, wrong level.
    for bad, reason in (({"value": 50.0, "unit": "mL/min/1.73m2"}, "UNCERTAINTY_MISSING_OR_NON_FINITE"),
                        ({**good_predictor(None, None, None), "value": 60.0}, "INTERVAL_DOES_NOT_CONTAIN_POINT"),
                        ({**good_predictor(None, None, None), "interval_level": 0.5}, "INTERVAL_LEVEL_NOT_THE_EVALUATED_LEVEL")):
        result = supervise(req("MODEL_PREDICTION", horizon=180, model="synthetic-egfr"), HISTORY, models=models,
                           predictor=lambda *a, bad=bad: bad)
        assert result["output_kind"] == "UNAVAILABLE" and reason in result["reasons"]


def test_survival_curve_checks():
    good = [{"horizon_days": 365, "survival_probability": 0.9, "event_probability": 0.1},
            {"horizon_days": 730, "survival_probability": 0.8, "event_probability": 0.2}]
    assert check_survival_estimates(good, (365, 730)) == []
    rising = [dict(good[0]), {"horizon_days": 730, "survival_probability": 0.95, "event_probability": 0.05}]
    assert check_survival_estimates(rising, (365, 730)) == ["SURVIVAL_INCREASES_WITH_HORIZON"]
    assert check_survival_estimates(good, (365,)) == ["HORIZON_NOT_EVALUATED: 730"]
    assert "PROBABILITY_OUTSIDE_0_1" in check_survival_estimates(
        [{"horizon_days": 365, "survival_probability": 1.2, "event_probability": -0.2}], (365,))
    assert check_survival_estimates([{"horizon_days": 365, "survival_probability": 0.9, "event_probability": 0.2}],
                                    (365,)) == ["SURVIVAL_AND_EVENT_PROBABILITIES_DO_NOT_SUM_TO_ONE"]
    assert check_survival_estimates(good, (365, 730), competing_risks=True) == [
        "COMPETING_RISKS_REQUIRE_CUMULATIVE_INCIDENCE_NOT_ONE_MINUS_SURVIVAL"]


def test_supervise_survival_checks_horizon_before_the_call_and_the_curve_after_it():
    spec = {"runnable": True, "horizons_days": [365, 730]}
    calls = []

    def predict(model_id, values, population_confirmed):
        calls.append(model_id)
        return {"estimates": [{"horizon_days": 365, "survival_probability": 0.9, "event_probability": 0.1},
                              {"horizon_days": 730, "survival_probability": 0.85, "event_probability": 0.15}],
                "checkpoint_sha256": "c" * 64}

    ok = supervise_survival("cox", 730, {}, True, contract=lambda m: spec, predict=predict)
    assert ok["output_kind"] == "SURVIVAL_ESTIMATE" and ok["estimate"]["survival_probability"] == 0.85
    assert supervise_survival("cox", 1000, {}, True, contract=lambda m: spec, predict=predict)["reasons"] == [
        "HORIZON_NOT_EVALUATED"]
    assert calls == ["cox"]  # the out-of-horizon request never reached the model
    blocked = supervise_survival("cox", 365, {}, True, contract=lambda m: {"runnable": False,
                                                                           "blockers": ["NO_POSITIVE_HELD_OUT_BRIER_SKILL"]},
                                 predict=predict)
    assert blocked["reasons"] == ["NO_POSITIVE_HELD_OUT_BRIER_SKILL"]
    broken = supervise_survival("cox", 365, {}, True, contract=lambda m: spec, predict=lambda *a, **k: {
        "estimates": [{"horizon_days": 365, "survival_probability": 0.7, "event_probability": 0.3},
                      {"horizon_days": 730, "survival_probability": 0.9, "event_probability": 0.1}]})
    assert broken["output_kind"] == "UNAVAILABLE" and broken["reasons"] == ["SURVIVAL_INCREASES_WITH_HORIZON"]


def test_api_supervises_case_scoped_lab_history_and_abstains_on_forward_requests(client, db_session, test_users):
    from app.models.entities import LabInvestigationReport

    user = test_users["clinician_a"]
    headers = get_auth_headers(user)
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-META10"}).json()["id"]
    for day, value in ((0, 61.0), (40, 58.5), (80, 55.0)):
        db_session.add(LabInvestigationReport(
            case_id=case_id, lab_name="Synthetic", report_title="Synthetic renal panel", sample_type="SERUM",
            collection_time=(T0 + timedelta(days=day)).isoformat(),
            test_results_json={"results": [{"test_name": "eGFR", "result_value": value, "unit": "mL/min/1.73m2"}]}))
    db_session.commit()
    url = f"/api/v1/cases/{case_id}/forecast-supervision"
    body = {"organ": "kidney", "endpoint_id": "egfr", "unit": "mL/min/1.73m2", "index_date": INDEX.isoformat()}
    history = client.post(url, headers=headers, json={**body, "requested_kind": "OBSERVED_HISTORY"})
    assert history.status_code == 200 and [h["value"] for h in history.json()["observed_history"]] == [61.0, 58.5, 55.0]
    forward = client.post(url, headers=headers, json={**body, "requested_kind": "MODEL_PREDICTION", "horizon_days": 180})
    assert forward.status_code == 200 and forward.json()["output_kind"] == "UNAVAILABLE"
    assert forward.json()["reasons"] == ["MODEL_UNAVAILABLE"] and forward.json()["prediction"] is None
    naive = client.post(url, headers=headers, json={**body, "requested_kind": "OBSERVED_HISTORY",
                                                    "index_date": "2026-06-01T00:00:00"})
    assert naive.json()["reasons"] == ["INDEX_DATE_INVALID_OR_WITHOUT_TIMEZONE"]
    assert client.post(url, headers=headers, json={**body, "requested_kind": "SURVIVAL_ESTIMATE"}).status_code == 422
    other = test_users["clinician_b"]
    assert client.post(url, headers=get_auth_headers(other), json={**body, "requested_kind": "OBSERVED_HISTORY"}).status_code in (403, 404)


def test_api_binds_source_names_to_the_endpoint_even_for_equal_units(client, db_session, test_users):
    from app.models.entities import LabInvestigationReport

    headers = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-ENDPOINT-BINDING"})
    case_id = case.json()["id"]
    db_session.add(LabInvestigationReport(
        case_id=case_id, lab_name="Synthetic", report_title="Source alias control", sample_type="SERUM",
        collection_time=T0.isoformat(),
        test_results_json={"results": [{"test_name": "Hemoglobin A1c", "result_value": 6.2, "unit": "%"}]},
    ))
    db_session.commit()
    url = f"/api/v1/cases/{case_id}/forecast-supervision"
    body = {"test_name": "Hemoglobin A1c", "unit": "%", "index_date": INDEX.isoformat(),
            "requested_kind": "OBSERVED_HISTORY"}
    denied = client.post(url, headers=headers, json={**body, "endpoint_id": "lvef", "organ": "heart"})
    assert denied.status_code == 422
    assert denied.json()["detail"] == "ENDPOINT_TEST_NAME_MISMATCH"
    permitted = client.post(url, headers=headers, json={**body, "endpoint_id": "hba1c", "organ": "endocrine"})
    assert permitted.status_code == 200
    assert [row["value"] for row in permitted.json()["observed_history"]] == [6.2]
