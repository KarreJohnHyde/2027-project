"""Chronological baseline arithmetic, leakage, refusal and protected persistence."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest
from pydantic import ValidationError

from app.services.temporal_evaluation import Protocol, evaluate
from tests.conftest import get_auth_headers


def protocol():
    observations = []
    for day in range(6):
        observations.append({"observed_at": (datetime(2025, 1, 1, tzinfo=timezone.utc)+timedelta(days=day)).isoformat(),
                             "value": float(day*2+1), "metric": "fictional_metric", "unit": "fixture_unit",
                             "source_id": f"fixture-source-{day}", "source_sha256": hashlib.sha256(f"fixture-{day}".encode()).hexdigest(),
                             "quality": "PASSED"})
    return {"schema_version": "medtwin.temporal-benchmark.v1", "evidence_kind": "SYNTHETIC_SOFTWARE_TEST",
            "dataset_id": "fictional-temporal-control", "dataset_version": "1", "split_manifest_sha256": "a"*64,
            "code_commit": "b"*40, "metric": "fictional_metric", "unit": "fixture_unit",
            "evaluation_start": "2025-01-03T00:00:00Z", "horizon_days": 1, "maximum_history_gap_days": 2,
            "patients": [{"patient_id": "fictional-subject", "split": "test", "observations": observations}]}


def test_known_linear_series_uses_only_past_and_actual_future_outcomes():
    result = evaluate(Protocol.model_validate(protocol()))
    assert result["n"] == 3 and result["metrics"]["linear"]["mae"] == 0
    assert result["metrics"]["persistence"]["mae"] == 2
    assert result["metrics"]["persistence"]["rmse"] == 2
    assert result["metrics"]["persistence"]["patients"] == 1
    assert result["metrics"]["linear"]["confidence_intervals_95"]["status"] == "NOT_COMPUTED_SMALL_PATIENT_SAMPLE"
    assert result["live_forecast_eligible"] is result["clinical_activation"] is False
    assert len(result["predictions"][0]["history_source_sha256"]) == 3
    assert result["predictions"][0]["outcome_source_sha256"] not in result["predictions"][0]["history_source_sha256"]
    assert result == evaluate(Protocol.model_validate(protocol()))


@pytest.mark.parametrize("kind,reason", [("patient", "DUPLICATE_PATIENT"), ("hash", "CROSS_PATIENT"),
                                         ("development", "TEMPORAL_SEAL"), ("date", "DUPLICATE_TIMESTAMPS"),
                                         ("unit", "INCOMPATIBLE"), ("naive", "TIMEZONE"), ("tolerance", "TOLERANCE")])
def test_invalid_pairing_chronology_and_units_are_refused(kind, reason):
    value = protocol()
    if kind in {"patient", "hash"}:
        other = deepcopy(value["patients"][0])
        if kind == "hash": other["patient_id"] = "another-subject"
        value["patients"].append(other)
    if kind == "development": value["patients"][0]["split"] = "train"
    if kind == "date": value["patients"][0]["observations"][1]["observed_at"] = value["patients"][0]["observations"][0]["observed_at"]
    if kind == "unit": value["patients"][0]["observations"][0]["unit"] = "other-unit"
    if kind == "naive": value["evaluation_start"] = "2025-01-03T00:00:00"
    if kind == "tolerance": value["tolerance_days"] = 1
    with pytest.raises(ValueError, match=reason): evaluate(Protocol.model_validate(value))


@pytest.mark.parametrize("bad", [True, "3.2", float("nan"), float("inf")])
def test_censored_or_nonfinite_observations_never_become_exact_values(bad):
    value = protocol(); value["patients"][0]["observations"][0]["value"] = bad
    with pytest.raises(ValidationError): Protocol.model_validate(value)
    value = protocol(); value["patients"][0]["observations"][0]["result_operator"] = "<"
    with pytest.raises(ValidationError): Protocol.model_validate(value)


def test_quality_missing_history_and_missing_outcome_have_explicit_refusals():
    value = protocol(); value["patients"][0]["observations"][0]["quality"] = "UNKNOWN"
    result = evaluate(Protocol.model_validate(value))
    assert result["n"] == 0 and result["metrics"]["linear"]["mae"] is None
    assert result["exclusions"][0]["reason"] == "HISTORY_QUALITY_NOT_PASSED"
    value = protocol(); value["minimum_history"] = 6
    assert evaluate(Protocol.model_validate(value))["exclusions"][0]["reason"] == "INSUFFICIENT_HISTORY"


def test_later_outcome_changes_do_not_change_earlier_predictions_and_overflow_is_refused():
    first = evaluate(Protocol.model_validate(protocol()))
    value = protocol(); value["patients"][0]["observations"][-1]["value"] = 1000.0
    second = evaluate(Protocol.model_validate(value))
    assert [p["predictions"] for p in first["predictions"]] == [p["predictions"] for p in second["predictions"]]
    value = protocol()
    for i, observation in enumerate(value["patients"][0]["observations"]):
        observation["value"] = (-1 if i % 2 else 1)*1e300
    result = evaluate(Protocol.model_validate(value))
    assert result["n"] == 0 and result["metrics"]["linear"]["mae"] is None


def test_patient_macro_weighting_and_cluster_interval_support():
    value = protocol()
    for i in range(1, 20):
        other = deepcopy(value["patients"][0]); other["patient_id"] = f"fictional-{i}"
        other["observations"] = other["observations"][:4]
        for j, observation in enumerate(other["observations"]):
            observation["source_id"] = f"fictional-{i}-{j}"
            observation["source_sha256"] = hashlib.sha256(f"fictional-{i}-{j}".encode()).hexdigest()
            observation["value"] = 5.0
        value["patients"].append(other)
    result = evaluate(Protocol.model_validate(value))
    assert result["n"] == 22
    assert result["metrics"]["persistence"]["patients"] == 20
    assert result["metrics"]["persistence"]["mae"] == pytest.approx(2/20)
    assert result["metrics"]["persistence"]["rmse"] == pytest.approx((4/20)**.5)
    assert result["metrics"]["linear"]["confidence_intervals_95"]["status"] == "PATIENT_CLUSTER_BOOTSTRAP"


@pytest.mark.private_workspace
def test_temporal_api_persists_refuses_private_input_and_protects_other_accounts(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    payload = json.dumps(protocol()).encode()
    response = client.post("/api/v1/evaluation/temporal-baselines", headers=headers,
                           files={"file": ("fixture.json", payload, "application/json")}, data={"deidentified": "true"})
    assert response.status_code == 200, response.text
    run = response.json(); assert run["n"] == 3 and run["live_forecast_eligible"] is False
    assert client.get(f"/api/v1/evaluation/runs/{run['run_id']}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/evaluation/runs/{run['run_id']}", headers=get_auth_headers(test_users["clinician_b"])).status_code == 404
    assert client.post("/api/v1/evaluation/temporal-baselines", headers=headers,
                       files={"file": ("fixture.json", payload)}, data={"deidentified": "false"}).status_code == 400
    invalid = client.post("/api/v1/evaluation/temporal-baselines", headers=headers,
                          files={"file": ("fixture.json", b'{"sensitive_value": "do-not-echo"}')}, data={"deidentified": "true"})
    assert invalid.status_code == 422 and "do-not-echo" not in invalid.text


def test_real_temporal_computation_requires_registry_rights(client, test_users):
    value = protocol(); value["evidence_kind"] = "DECLARED_DEIDENTIFIED_RESEARCH"
    response = client.post("/api/v1/evaluation/temporal-baselines", headers=get_auth_headers(test_users["clinician_a"]),
                           files={"file": ("fixture.json", json.dumps(value).encode())}, data={"deidentified": "true"})
    assert response.status_code == 403
