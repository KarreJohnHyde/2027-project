"""Offline META-09 governance status and its snapshot (synthetic stores only)."""
import json

import pytest

from ml_training import model_governance_report as report
from ml_training.model_lifecycle import SERVING_REGISTRY_DIR, LifecycleStore

SHA = "a" * 64


def test_missing_stores_read_as_disabled_and_empty_and_nothing_is_created(tmp_path):
    life, watch = tmp_path / "lifecycle", tmp_path / "monitoring"
    status = report.governance_status("synthetic-model", lifecycle_dir=life, monitoring_dir=watch)
    assert status["read_only"] is True and status["automatic_actions"] == "NONE"
    assert status["lifecycle"]["policy"]["enabled"] is False and status["lifecycle"]["policy"]["auto_promote"] is False
    assert status["lifecycle"]["candidates"] == [] and status["lifecycle"]["research_champion"] is None
    assert status["monitoring"]["policy"]["enabled"] is False and status["monitoring"]["drift_reports"] == 0
    assert not life.exists() and not watch.exists()


def test_candidates_champion_rollback_target_and_latest_drift_are_reported_for_this_model_only(tmp_path):
    life, watch = tmp_path / "lifecycle", tmp_path / "monitoring"
    store = LifecycleStore(life)
    store.propose("cand-1", model_id="synthetic-model", base_checkpoint_sha256=SHA, actor="test", reason="synthetic")
    store.propose("cand-other", model_id="other-model", base_checkpoint_sha256=SHA, actor="test", reason="synthetic")
    (life / "champions").mkdir()
    (life / "champions" / "synthetic-model.json").write_text(json.dumps(
        {"candidate_id": "cand-1", "checkpoint_sha256": SHA, "set_utc": "2026-11-27T00:00:00+00:00",
         "previous": {"candidate_id": "cand-0"}}), encoding="utf-8")
    (watch / "drift" / "synthetic-model").mkdir(parents=True)
    for number, level in ((1, "STABLE"), (2, "DRIFT_SUSPECTED")):
        (watch / "drift" / "synthetic-model" / f"{number:06d}.json").write_text(json.dumps(
            {"status": level, "reasons": ["psi"], "registered_utc": "x", "reference_version": 1}), encoding="utf-8")
    status = report.governance_status("synthetic-model", lifecycle_dir=life, monitoring_dir=watch)
    assert [c["candidate_id"] for c in status["lifecycle"]["candidates"]] == ["cand-1"]
    assert status["lifecycle"]["candidates"][0]["state"] == "REGISTERED"
    assert status["lifecycle"]["events"] == 2 and status["lifecycle"]["chain_intact"] is True
    assert status["lifecycle"]["research_champion"]["candidate_id"] == "cand-1"
    assert status["lifecycle"]["rollback_target"] == "cand-0" and status["lifecycle"]["serving_registry_changed"] is False
    assert status["monitoring"]["drift_reports"] == 2 and status["monitoring"]["latest_drift"]["status"] == "DRIFT_SUSPECTED"
    assert report.known_model_ids(life, watch) == ["other-model", "synthetic-model"]


def test_a_policy_asking_for_unsafe_behaviour_is_reported_refused_not_applied(tmp_path):
    life, watch = tmp_path / "lifecycle", tmp_path / "monitoring"
    life.mkdir()
    watch.mkdir()
    (life / "policy.json").write_text(json.dumps({"auto_promote": True}), encoding="utf-8")
    (watch / "policy.json").write_text(json.dumps({"influence_serving": True}), encoding="utf-8")
    status = report.governance_status("synthetic-model", lifecycle_dir=life, monitoring_dir=watch)
    assert status["lifecycle"]["policy"] == {"status": "POLICY_REFUSED", "reason": "POLICY_AUTO_PROMOTE_NOT_PERMITTED"}
    assert status["monitoring"]["policy"] == {"status": "POLICY_REFUSED", "reason": "POLICY_SERVING_INFLUENCE_NOT_PERMITTED"}
    snapshot = report.snapshot(lifecycle_dir=life, monitoring_dir=watch)
    assert snapshot["store_wide"]["lifecycle"]["policy"]["status"] == "POLICY_REFUSED"
    assert snapshot["store_wide"]["monitoring"]["policy"]["status"] == "POLICY_REFUSED"


def test_the_snapshot_is_read_only_durable_and_never_written_into_the_serving_registry(tmp_path):
    life, watch = tmp_path / "lifecycle", tmp_path / "monitoring"
    out = tmp_path / "governance" / "status-snapshot.json"
    value = report.write_snapshot(out, ["requested-model"], lifecycle_dir=life, monitoring_dir=watch)
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written == value and written["schema"] == report.SNAPSHOT_SCHEMA
    assert written["read_only"] is True and written["automatic_actions"] == "NONE"
    assert list(written["models"]) == ["requested-model"]
    assert not life.exists() and not watch.exists()
    with pytest.raises(ValueError, match="SNAPSHOT_INSIDE_SERVING_REGISTRY"):
        report.write_snapshot(SERVING_REGISTRY_DIR / "governance.json", lifecycle_dir=life, monitoring_dir=watch)
    assert not (SERVING_REGISTRY_DIR / "governance.json").exists()


def test_the_cli_writes_the_snapshot(tmp_path, monkeypatch, capsys):
    from ml_training import model_lifecycle, model_monitoring

    monkeypatch.setattr(model_lifecycle, "DEFAULT_STORE", tmp_path / "lifecycle")
    monkeypatch.setattr(model_monitoring, "DEFAULT_STORE", tmp_path / "monitoring")
    out = tmp_path / "snapshot.json"
    assert report.main(["snapshot", "--model-id", "clinical_rules_v1", "--out", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["models"] == ["clinical_rules_v1"]
    assert json.loads(out.read_text(encoding="utf-8"))["models"]["clinical_rules_v1"]["lifecycle"]["policy"]["enabled"] is False
