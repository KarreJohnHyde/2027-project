"""Backend API tests for META-02 (PAD-UFES-20 paired fusion/stacking pilot) endpoint."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.routers import research as research_router
from tests.conftest import get_auth_headers
from tests.private_artifacts import require_files


def test_fusion_pilot_requires_authentication(client: TestClient):
    response = client.get("/api/v1/research/fusion-pilot")
    assert response.status_code == 401


def test_fusion_pilot_returns_verified_workspace_artifact(client: TestClient, test_users):
    require_files(research_router.FUSION_PILOT_RESULT)  # the pilot's result file stays out of the public repository
    headers = get_auth_headers(test_users["admin"])
    response = client.get("/api/v1/research/fusion-pilot", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "AVAILABLE"
    assert body["protocol_verified"] is True
    assert body["protocol_id"] == "padufes-fusion-pilot-v1"
    assert set(body["arms"].keys()) >= {
        "A_image_only",
        "B_metadata_only",
        "C_early_concat",
        "D_late_weighted",
        "E_stacked",
        "F_masked_gated",
    }
    assert body["paired"]["E_stacked_minus_A_image_only"]["excludes_zero"] is False


def test_fusion_pilot_handles_missing_artifact(client: TestClient, test_users, monkeypatch, tmp_path: Path):
    headers = get_auth_headers(test_users["admin"])
    monkeypatch.setattr(research_router, "FUSION_PILOT_RESULT", tmp_path / "missing.json")
    response = client.get("/api/v1/research/fusion-pilot", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "NOT_AVAILABLE"
    assert body["protocol_verified"] is False
    assert body["arms"] == {}
    assert body["paired"] == {}


def test_fusion_pilot_detects_protocol_sha_mismatch(client: TestClient, test_users, monkeypatch, tmp_path: Path):
    headers = get_auth_headers(test_users["admin"])
    result_file = tmp_path / "result.json"
    result_file.write_text(
        json.dumps({"protocol_id": "padufes-fusion-pilot-v1", "protocol_sha256": "0" * 64, "arms": {}, "paired": {}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(research_router, "FUSION_PILOT_RESULT", result_file)
    response = client.get("/api/v1/research/fusion-pilot", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "PROTOCOL_MISMATCH"
    assert body["protocol_verified"] is False


def test_fusion_pilot_allows_clinician_role(client: TestClient, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    response = client.get("/api/v1/research/fusion-pilot", headers=headers)
    assert response.status_code == 200
