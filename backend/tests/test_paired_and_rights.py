import hashlib
import json
import pytest
from app.services.paired_evaluation import Protocol, evaluate
from app.services.resource_rights import FIELDS, gate_file, operation_gate
from tests.conftest import get_auth_headers


def protocol():
    rows = []
    for index in range(4):
        patient = f"synthetic-{index}"; label = index % 2
        mods = ["image", "document"] if index != 2 else ["image"]
        rows.append({"sample_id": patient, "patient_id": patient, "target_observed_at": "2026-01-01T00:00:00Z", "y_true": label,
            "sources": [{"modality": mod, "patient_id": patient, "evidence_id": f"{patient}:{mod}", "sha256": hashlib.sha256(f"{patient}:{mod}".encode()).hexdigest(), "observed_at": "2026-01-01T00:00:00Z"} for mod in mods],
            "predictions": {"image": .8 if label else .2, "fusion": (.7 if label else .3) if len(mods) == 2 else None}})
    return {"schema_version": "medtwin.paired-benchmark.v1", "evidence_kind": "SYNTHETIC_SOFTWARE_TEST", "dataset_id": "synthetic-paired", "dataset_version": "fixture-v1", "split_manifest_sha256": "a"*64, "code_commit": "b"*40,
            "target": "Synthetic binary label (software fixture)", "split": "test", "training_patient_ids": ["other"],
            "arms": {"image": {"modalities": ["image"], "checkpoint_sha256": "c"*64}, "fusion": {"modalities": ["image", "document"], "checkpoint_sha256": "d"*64}}, "rows": rows}


def test_paired_comparisons_use_common_cohort_and_preserve_missing_sources():
    result = evaluate(Protocol.model_validate(protocol()))
    assert result["arms"]["image"]["n"] == 4 and result["arms"]["fusion"]["n"] == 3
    assert result["comparisons"][0]["n"] == 3
    assert result["source_audit"][2]["missing_modality_mask"]["document"]
    assert result["source_audit"][2]["modality_level_predictions"]["fusion"] is None
    assert not result["clinical_activation"] and result["reporting_status"] == "SYNTHETIC_SOFTWARE_TEST"


def test_adaptive_arm_reports_used_modalities_and_excludes_sources_available_after_index():
    data = protocol()
    data["arms"]["fusion"]["minimum_modalities"] = 1
    for row in data["rows"]:
        row["predictions"]["fusion"] = .75 if row["y_true"] else .25
        row["prediction_modalities"] = {"fusion": [source["modality"] for source in row["sources"]]}
    empty = {
        "sample_id": "empty", "patient_id": "empty", "target_observed_at": "2026-01-02T00:00:00Z",
        "y_true": 1, "sources": [], "predictions": {"image": None, "fusion": None},
    }
    data["rows"].append(empty)
    result = evaluate(Protocol.model_validate(data))
    assert result["modality_coverage"]["image"]["arm_predictions"]["fusion"] == 1
    assert result["modality_coverage"]["none"]["arm_predictions"]["fusion"] == 0
    assert result["comparisons"][0]["auprc_left_minus_right"] == 0
    row = data["rows"][0]
    row["prediction_at"] = "2026-01-01T01:00:00Z"
    row["target_observed_at"] = "2026-01-01T03:00:00Z"
    row["sources"][0]["available_at"] = "2026-01-01T02:00:00Z"
    with pytest.raises(ValueError, match="FUTURE_SOURCE_LEAKAGE"):
        evaluate(Protocol.model_validate(data))


@pytest.mark.parametrize("fault", ["patient", "window", "training", "duplicate", "missing", "probability", "quality", "applicability"])
def test_paired_leakage_time_identity_and_missing_input_refusals(fault):
    data = protocol()
    if fault == "patient": data["rows"][0]["sources"][0]["patient_id"] = "another"
    if fault == "window": data["rows"][0]["sources"][0]["observed_at"] = "2027-01-01T00:00:00Z"
    if fault == "training": data["training_patient_ids"].append("synthetic-0")
    if fault == "duplicate": data["rows"][1]["sources"][0]["sha256"] = data["rows"][0]["sources"][0]["sha256"]
    if fault == "missing": data["rows"][2]["predictions"]["fusion"] = .5
    if fault == "probability": data["rows"][0]["predictions"]["image"] = 1.1
    if fault == "quality": data["rows"][0]["sources"][0]["quality_status"] = "FAILED"
    if fault == "applicability": data["rows"][0]["sources"][0]["applicability_status"] = "UNSUPPORTED"
    with pytest.raises(ValueError): evaluate(Protocol.model_validate(data))


def test_paired_api_is_authenticated_persistent_and_never_reporting_eligible(client, test_users):
    payload = json.dumps(protocol()).encode()
    headers = get_auth_headers(test_users["clinician_a"])
    url = "/api/v1/evaluation/paired"
    assert client.post(url, files={"file": ("fixture.json", payload)}, data={"deidentified": "true"}).status_code == 401
    result = client.post(url, headers=headers, files={"file": ("fixture.json", payload)}, data={"deidentified": "true"})
    assert result.status_code == 200, result.text
    saved = client.get(f"/api/v1/evaluation/runs/{result.json()['run_id']}", headers=headers)
    assert saved.json()["arms"]["fusion"]["n"] == 3
    assert saved.json()["evaluation_context"]["reporting_status"] == "EXPLORATORY"
    real = protocol(); real["evidence_kind"] = "DECLARED_DEIDENTIFIED_RESEARCH"
    assert client.post(url, headers=headers, files={"file": ("fixture.json", json.dumps(real).encode())}, data={"deidentified": "true"}).status_code == 403


def test_rights_are_bound_to_evidence_resource_hash_and_noncommercial_state(tmp_path):
    evidence = tmp_path / "terms.txt"; evidence.write_text("SYNTHETIC SOFTWARE RIGHTS FIXTURE")
    record = dict.fromkeys(FIELDS)
    record.update(resource_id="fixture:weights", resource_type="weights", name="Synthetic weights", approval_status="NON_COMMERCIAL", licence_spdx="CC-BY-NC-4.0", file_hash="a"*64,
                  commercial_use=True, research_use=True, training_use=True, redistribution_allowed=False,
                  reviewer="synthetic-reviewer", review_date="2026-11-16", rights_evidence=[{"path": "terms.txt", "sha256": hashlib.sha256(evidence.read_bytes()).hexdigest()}])
    required = [{"resource_id": record["resource_id"], "sha256": "a"*64}]
    assert operation_gate([record], [], "research", tmp_path)["blockers"] == ["RIGHTS_REQUIREMENTS_MISSING"]
    assert operation_gate([record], required, "research", tmp_path)["allowed"]
    assert not operation_gate([record], required, "commercial", tmp_path)["allowed"]
    record["licence_name"] = "MIT display change"  # display fields cannot clear an authoritative restriction
    assert not operation_gate([record], required, "commercial", tmp_path)["allowed"]
    assert not operation_gate([record], required, "redistribution", tmp_path)["allowed"]
    required[0]["sha256"] = "b"*64
    assert not operation_gate([record], required, "research", tmp_path)["allowed"]
    required[0]["sha256"] = "a"*64; evidence.write_text("CHANGED")
    assert not operation_gate([record], required, "research", tmp_path)["allowed"]
    path = tmp_path / "inventory.json"; path.write_text(json.dumps({"schema_version": "medtwin.rights.v1", "resources": [record]}))
    assert not gate_file(path, required, "research", tmp_path, required_types=("dataset", "annotations", "code", "weights"))["allowed"]
