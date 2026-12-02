import json
from pathlib import Path

from scripts import audit_v8_asset_inventory as v8


def test_resolve_task_payload_never_treats_root_existence_as_dataset_presence(tmp_path):
    # Create generic workspace root and MedTwin_Datasets container, but delete one dataset and omit another
    (tmp_path / "MedTwin_Datasets").mkdir()
    (tmp_path / "kvasir-dataset-v2").mkdir()
    moved = tmp_path / "moved.json"
    moved.write_text(json.dumps({
        "items": [
            {"from": str(tmp_path / "heart.csv"), "to": str(tmp_path / "quarantine/heart.csv"), "reason": "root file of voc-images-root"},
            {"from": str(tmp_path / "_imports/archives/archive_00"), "to": str(tmp_path / "quarantine/archive_00"), "reason": "brain-ct-hemorrhage-binary"},
        ]
    }), encoding="utf-8")
    cleanup = tmp_path / "perm.json"
    cleanup.write_text(json.dumps({
        "d_drive_entries": [
            {"path": str(tmp_path / "quarantine/heart.csv"), "status": "DELETED"},
            {"path": str(tmp_path / "quarantine/archive_00"), "status": "DELETED"},
            {"path": str(tmp_path / "quarantine/Brain_Data_Organised"), "status": "DELETED"},
        ]
    }), encoding="utf-8")

    reasons, paths, basenames = v8.load_cleanup_records(moved, cleanup)

    present = v8.resolve_task_payload({"id": "kvasir-v2", "location": str(tmp_path)}, tmp_path, reasons, paths, basenames)
    assert present[0] == "VERIFIED_PRESENT"

    root_csv_deleted = v8.resolve_task_payload({"id": "heart-csv", "location": str(tmp_path)}, tmp_path, reasons, paths, basenames)
    assert root_csv_deleted[0] == "INTENTIONALLY_ABSENT"

    non_root_deleted = v8.resolve_task_payload(
        {"id": "brain-ct-hemorrhage-binary", "location": str(tmp_path / "_imports/archives/archive_00")},
        tmp_path,
        reasons,
        paths,
        basenames,
    )
    assert non_root_deleted[0] == "INTENTIONALLY_ABSENT"

    unrecorded_missing = v8.resolve_task_payload({"id": "nih-chestxray14", "location": str(tmp_path)}, tmp_path, reasons, paths, basenames)
    assert unrecorded_missing[0] == "MISSING"


def test_reconcile_source_archive_matches_sha256_and_manifest_keys(tmp_path):
    am = tmp_path / "MOVE-MANIFEST.json"
    am.write_text(json.dumps([
        {"relative": "archives\\archive (10).zip", "sha256": "abc123"}
    ]), encoding="utf-8")
    shas, names = v8.load_archive_relocation_index(am, None)

    assert v8.reconcile_source_archive({"source_archive": "archive (10).zip", "source_sha256": "ABC123"}, shas, names, "INTENTIONALLY_ABSENT") == "RELOCATED_SHA256_MATCH"
    assert v8.reconcile_source_archive({"source_archive": "https://zenodo.org/record/1/files/a.zip"}, shas, names, "VERIFIED_PRESENT") == "PUBLISHER_URL_OR_SERIES_SPEC"
    assert v8.reconcile_source_archive({"source_archive": "archive (25).zip", "source_sha256": "fff"}, shas, names, "VERIFIED_PRESENT") == "HISTORICAL_ZIP_NOT_RETAINED_PAYLOAD_PRESENT"
    assert v8.reconcile_source_archive({"source_archive": "archive (99).zip", "source_sha256": "fff"}, shas, names, "INTENTIONALLY_ABSENT") == "HISTORICAL_ZIP_NOT_RETAINED_INTENTIONALLY_ABSENT"
    assert v8.reconcile_source_archive({"source_archive": "archive (99).zip"}, shas, names, "MISSING") == "ARCHIVE_AND_PAYLOAD_UNCONFIRMED"


def test_run_audit_on_synthetic_workspace_enforces_4_axes_and_rights_deltas(tmp_path):
    (tmp_path / "dataset_registry").mkdir()
    (tmp_path / "model_registry").mkdir()
    (tmp_path / "rights_registry").mkdir()
    (tmp_path / "_derived/datasets/rsna-ich-25d").mkdir(parents=True)
    (tmp_path / "artifacts/third_party/radgraph/radgraph-xl").mkdir(parents=True)
    (tmp_path / "public/anatomy").mkdir(parents=True)
    (tmp_path / "ckpt").mkdir()
    ckpt_file = tmp_path / "ckpt/model.pt"
    ckpt_file.write_bytes(b"weights")
    sha = v8.sha256_file(ckpt_file)

    (tmp_path / "dataset_registry/tasks.json").write_text(json.dumps({
        "datasets": [
            {"id": "rsna-ich-2019-png", "location": str(tmp_path), "license": {"status": "VERIFIED"}, "source_archive": "RSNA_PNG/rsna-ich-png.zip", "tasks": []},
        ]
    }), encoding="utf-8")
    (tmp_path / "docs/research").mkdir(parents=True)
    (tmp_path / "docs/research/MODEL_EVALUATION_LEDGER.json").write_text(json.dumps({
        "records": [{"model_id": "m_ok", "status": "TARGET_NOT_MET"}]
    }), encoding="utf-8")
    (tmp_path / "artifacts/ops-staging").mkdir(parents=True)
    (tmp_path / "artifacts/ops-staging/model-readiness-20261123.json").write_text(json.dumps({
        "models": [{"model_id": "m_ok", "gate": {"allowed": True}, "contract": {"input_compatibility": "PASS", "output_validity": "PASS"}}]
    }), encoding="utf-8")
    (tmp_path / "model_registry/models.json").write_text(json.dumps({
        "models": [
            {"model_id": "m_ok", "status": "READY_UNVALIDATED", "weights_path": "ckpt/model.pt", "artifact_bundle": {"checkpoint_path": "ckpt/model.pt", "checkpoint_sha256": sha}},
            {"model_id": "medcat_adapter", "status": "WEIGHTS_MISSING", "weights_path": None, "artifact_bundle": {"checkpoint_path": None}},
        ]
    }), encoding="utf-8")
    (tmp_path / "rights_registry/resources.json").write_text(json.dumps({
        "resources": [
            {"resource_id": "m_ok:weights", "resource_type": "weights", "approval_status": "REVIEW_REQUIRED"},
        ]
    }), encoding="utf-8")
    (tmp_path / "public/anatomy/manifest.json").write_text(json.dumps({"totals": {"systems": 1, "variants": 2, "atlas_structures": 10}, "systems": [{"id": "heart", "variants": ["v1", "v2"]}]}), encoding="utf-8")

    result = v8.run_audit(tmp_path, moved_json=None, cleanup_json=None, archive_manifest=None, d_archives=None, verify_hashes=True)
    assert result["summary"]["tasks_missing_from_rights_registry"] == ["rsna-ich-2019-png"]
    assert result["summary"]["models_missing_from_rights_registry"] == ["medcat_adapter"]
    assert result["datasets"][0]["rights"] == "BLOCKED"
    assert result["models"][0]["physical"] == "VERIFIED_PRESENT"
    assert result["summary"]["canonical_checkpoints_hash_verified"] is True
    assert result["models"][0]["checkpoint_sha256_observed"] == sha
    assert result["models"][0]["runtime"] == "E2E_PASSED"
    assert result["models"][0]["science"] == "RESEARCH_ONLY"
    assert result["models"][1]["physical"] == "INTENTIONALLY_ABSENT"
    assert result["models"][1]["runtime"] == "DEPENDENCY_BLOCKED"
    assert result["models"][1]["science"] == "NOT_EVALUATED"
    assert result["derived_datasets"][0]["status"] == "EMPTY_DEFERRED"

    csv_path = tmp_path / "out.csv"
    v8.write_csv(result, csv_path)
    assert "patient_id" not in csv_path.read_text(encoding="utf-8").lower()

    ckpt_file.write_bytes(b"replacement")
    second = v8.run_audit(tmp_path, moved_json=None, cleanup_json=None, archive_manifest=None, d_archives=None, verify_hashes=True)
    assert second["models"][0]["hash_status"] == "MISMATCH"
    assert second["models"][0]["runtime"] == "ARTIFACT_BLOCKED"
    assert second["summary"]["canonical_checkpoints_hash_verified"] is False
    assert second["summary"]["canonical_checkpoint_matches"] == 0
    assert all(row["state"] == "NO_STATE_RECORDED" for row in second["unregistered_candidates"])
    assert "LOADABLE" not in csv_path.read_text(encoding="utf-8")
