"""META-09 governance status as served: read only from the offline snapshot, never from the stores themselves.

Synthetic stores only (no model, patient or upload data). The store-level logic is tested in
scripts/tests/test_model_governance_report.py.
"""
import json

from ml_training.model_governance_report import governance_status as offline_status
from ml_training.model_governance_report import write_snapshot
from ml_training.model_lifecycle import LifecycleStore

from app.services import model_governance
from app.services.model_governance import governance_status
from tests.conftest import get_auth_headers

SHA = "a" * 64


def _stores(tmp_path):
    life, watch = tmp_path / "lifecycle", tmp_path / "monitoring"
    store = LifecycleStore(life)
    store.propose("cand-1", model_id="synthetic-model", base_checkpoint_sha256=SHA, actor="test", reason="synthetic")
    (life / "champions").mkdir()
    (life / "champions" / "synthetic-model.json").write_text(json.dumps(
        {"candidate_id": "cand-1", "checkpoint_sha256": SHA, "set_utc": "2026-11-27T00:00:00+00:00",
         "previous": {"candidate_id": "cand-0"}}), encoding="utf-8")
    (watch / "drift" / "synthetic-model").mkdir(parents=True)
    (watch / "drift" / "synthetic-model" / "000001.json").write_text(json.dumps(
        {"status": "DRIFT_SUSPECTED", "reasons": ["psi"], "registered_utc": "x", "reference_version": 1}), encoding="utf-8")
    return life, watch


def test_a_missing_snapshot_is_reported_and_never_filled_with_defaults(tmp_path):
    status = governance_status("synthetic-model", snapshot_path=tmp_path / "none.json")
    assert status["snapshot"]["status"] == "NO_SNAPSHOT" and "model_governance_report snapshot" in status["snapshot"]["refresh_command"]
    assert status["lifecycle"] is None and status["monitoring"] is None
    assert status["read_only"] is True and status["automatic_actions"] == "NONE"


def test_a_listed_model_is_served_exactly_as_the_offline_status(tmp_path):
    life, watch = _stores(tmp_path)
    out = tmp_path / "snapshot.json"
    write_snapshot(out, lifecycle_dir=life, monitoring_dir=watch)
    served = governance_status("synthetic-model", snapshot_path=out)
    offline = offline_status("synthetic-model", lifecycle_dir=life, monitoring_dir=watch)
    assert served["snapshot"]["status"] == "OK" and served["snapshot"]["model_listed"] is True
    assert served["lifecycle"] == offline["lifecycle"] and served["monitoring"] == offline["monitoring"]
    assert served["lifecycle"]["rollback_target"] == "cand-0"
    assert served["monitoring"]["latest_drift"]["status"] == "DRIFT_SUSPECTED"


def test_an_unlisted_model_gets_store_wide_policies_and_nothing_else(tmp_path):
    life, watch = _stores(tmp_path)
    out = tmp_path / "snapshot.json"
    write_snapshot(out, lifecycle_dir=life, monitoring_dir=watch)
    status = governance_status("other-model", snapshot_path=out)
    assert status["snapshot"]["model_listed"] is False
    assert status["lifecycle"]["policy"]["enabled"] is False and status["lifecycle"]["candidates"] == []
    assert status["lifecycle"]["research_champion"] is None and status["lifecycle"]["serving_registry_changed"] is False
    assert status["monitoring"]["policy"]["enabled"] is False and status["monitoring"]["drift_reports"] == 0


def test_unreadable_unknown_or_not_read_only_snapshots_are_refused(tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text("{not json", encoding="utf-8")
    assert governance_status("m", snapshot_path=path)["snapshot"]["status"] == "SNAPSHOT_UNREADABLE"
    path.write_text(json.dumps({"schema": "other", "models": {}}), encoding="utf-8")
    assert governance_status("m", snapshot_path=path)["snapshot"]["status"] == "SNAPSHOT_SCHEMA_UNKNOWN"
    path.write_text(json.dumps({"schema": model_governance.SNAPSHOT_SCHEMA, "models": {}, "read_only": True,
                                "automatic_actions": "PROMOTE"}), encoding="utf-8")
    refused = governance_status("m", snapshot_path=path)
    assert refused["snapshot"]["status"] == "SNAPSHOT_REFUSED_NOT_READ_ONLY" and refused["lifecycle"] is None


def test_the_api_reports_governance_for_registered_models_only(client, test_users, monkeypatch, tmp_path):
    monkeypatch.setattr(model_governance, "SNAPSHOT", tmp_path / "status-snapshot.json")
    headers = get_auth_headers(test_users["clinician_a"])
    response = client.get("/api/v1/models/clinical_rules_v1/governance", headers=headers)
    assert response.status_code == 200
    assert response.json()["automatic_actions"] == "NONE" and response.json()["snapshot"]["status"] == "NO_SNAPSHOT"
    assert client.get("/api/v1/models/not-a-model/governance", headers=headers).status_code == 404
    assert client.get("/api/v1/models/clinical_rules_v1/governance").status_code in (401, 403)
