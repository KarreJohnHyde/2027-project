import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from app.services.document_field_evaluation import Artifact, evaluate
from tests.conftest import get_auth_headers

FIXTURES = Path(__file__).resolve().parents[2] / "docs/fixtures"


def artifacts():
    return [json.loads((FIXTURES/f"document-fields-{role}-v1.json").read_text()) for role in ("gold", "prediction")]


def test_exact_decimal_metrics_and_screenshot_penalty():
    a, b = artifacts()
    b["documents"][0]["fields"][0]["value"] = "3"
    good = evaluate(Artifact.model_validate(a), Artifact.model_validate(b))
    assert good["joint_precision"] == good["joint_recall"] == good["mean_box_iou"] == 1
    b["documents"][1]["fields"] = copy.deepcopy(b["documents"][0]["fields"])
    result = evaluate(Artifact.model_validate(a), Artifact.model_validate(b))
    assert result["joint_precision"] == .5 and result["software_capture_false_positives"] == 1
    assert result["clinical_activation"] is result["independent_reference_verified"] is False
    b["documents"][0]["fields"][0]["unit"] = "other_fixture_unit"
    assert evaluate(Artifact.model_validate(a), Artifact.model_validate(b))["joint_correct"] == 0


@pytest.mark.parametrize("mutation", ["hash", "subject_leak", "site_leak", "duplicate", "software_gold", "nonfinite", "out_of_page"])
def test_invalid_reference_manifests_fail_closed(mutation):
    a, b = artifacts()
    if mutation == "hash": b["documents"][0]["source_sha256"] = "c"*64
    if mutation in {"subject_leak", "site_leak"}:
        for artifact in (a, b):
            artifact["documents"][1]["split"] = "external_test" if mutation == "site_leak" else "development"
            if mutation == "subject_leak": artifact["documents"][1]["subject_group"] = artifact["documents"][0]["subject_group"]
    if mutation == "duplicate": a["documents"][0]["fields"] *= 2
    if mutation == "software_gold": a["documents"][1]["fields"] = copy.deepcopy(a["documents"][0]["fields"])
    if mutation == "nonfinite": b["documents"][0]["fields"][0]["value"] = "NaN"
    if mutation == "out_of_page": b["documents"][0]["fields"][0]["page"] = 2
    with pytest.raises((ValueError, ValidationError)): evaluate(Artifact.model_validate(a), Artifact.model_validate(b))


def test_field_evaluation_is_persisted_and_private(client, test_users):
    gold, pred = artifacts()
    headers = get_auth_headers(test_users["clinician_a"])
    files = {"gold": ("reference.json", json.dumps(gold), "application/json"), "predictions": ("prediction.json", json.dumps(pred), "application/json")}
    assert client.post("/api/v1/evaluation/document-fields", headers=headers, files=files, data={"deidentified":"false", "independently_annotated":"true"}).status_code == 400
    response = client.post("/api/v1/evaluation/document-fields", headers=headers, files=files, data={"deidentified":"true", "independently_annotated":"true"})
    assert response.status_code == 200, response.text
    data = response.json(); assert data["joint_recall"] == 1
    reopened = client.get(f"/api/v1/evaluation/runs/{data['run_id']}", headers=headers)
    assert reopened.status_code == 200
    assert client.get(f"/api/v1/evaluation/runs/{data['run_id']}", headers=get_auth_headers(test_users["clinician_b"])).status_code in {403,404}
