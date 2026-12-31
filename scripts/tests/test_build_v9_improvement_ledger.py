import hashlib
import json
from pathlib import Path

import pytest

from scripts import build_v9_improvement_ledger as v9
from scripts import diagnose_v9_train_val as diag
from scripts.tests.private_artifact_guard import require_private_path

ROOT = Path(__file__).resolve().parents[2]
REQUIRED_V9_ENTRY_FIELDS = (
    "entry_id",
    "entry_kind",
    "task",
    "organ_or_domain",
    "architecture_and_source",
    "checkpoint_identity",
    "dataset_and_version",
    "split_separation",
    "baseline_metrics",
    "current_candidate_metrics",
    "target_metric_v9",
    "remaining_gap_to_target",
    "confidence_intervals_and_subgroups",
    "root_causes",
    "candidate_improvements",
    "proposed_experiment_and_budget",
    "rights_and_approval_status",
    "functional_readiness",
    "scientific_readiness_v9",
    "independent_validation_requirement",
    "remaining_limitations",
)
V9_PROTOCOLS = (
    "hc18-fetal-head-highres-v9.json",
    "kvasir-v2-convnext-v9.json",
    "fetal-planes-highres-v9.json",
    "msd-liver-cascaded-gpu-v9.json",
    "arcade-stenosis-highres-v9.json",
    "gastrovision-convnext-v9.json",
    "cnmc-all-convnext-v9.json",
    "mura-study-convnext-v9.json",
    "pad-ufes-multimodal-v9.json",
    "echonet-ood-recal-v9.json",
    "acdc-cardiac-gpu-v9.json",
    "isles22-stroke-gpu-v9.json",
    "msd-glioma-gpu-v9.json",
    "msd-hippocampus-gpu-v9.json",
    "msd-pancreas-cascaded-gpu-v9.json",
)


def test_diagnose_v9_train_val_strictly_never_inspects_test_splits():
    derived = ROOT / "_derived" / "datasets"
    require_private_path(derived, directory=True)  # prepared manifests stay out of the public repository
    payload = diag.run_diagnostics(ROOT)
    assert payload["leakage_policy"].startswith("ONLY train and val")
    assert len(payload["datasets"]) == 14
    for slug, info in payload["datasets"].items():
        assert info["splits_inspected"] == ["train", "val"], slug
        assert "test" not in info["splits"]
        assert len(info["manifest_sha256"]) == 64


def test_fifteen_v9_protocols_are_approval_gated_and_hash_pinned():
    proto_dir = ROOT / "docs/validation/protocols"
    assert len(V9_PROTOCOLS) == 15
    for fname in V9_PROTOCOLS:
        data = json.loads((proto_dir / fname).read_text(encoding="utf-8"))
        assert data["schema_version"] == "medtwin.v9-training-protocol.v1"
        if data["state"] == "RUNS_APPROVED":
            # Run approval flips only with the owner's recorded decision and the pre-run receipts in the protocol itself.
            assert data["runs_approved"] is True, fname
            assert "OWNER_DECISIONS_2026-12-09.md" in data["approvals"]["runs"], fname
            assert data["pre_run_receipts"]["training_code_commit"], fname
        else:
            assert data["state"] == "PROPOSED_AWAITING_OWNER_APPROVAL", fname
            assert data["runs_approved"] is False, fname
        assert data["promotion_approved"] is False
        assert len(data["data"]["manifest_sha256"]) == 64
        assert ("0.98" in data["targets"]["v9_strict_objective"]) or ("METRIC_NOT_COMPARABLE" in data["targets"]["v9_strict_objective"])
        assert data["targets"]["external_validation_required"] is True


def _baselines():
    """Each V9 protocol's file name, baseline model and baseline checkpoint hash."""
    for fname in V9_PROTOCOLS:
        protocol = json.loads((ROOT / "docs/validation/protocols" / fname).read_text(encoding="utf-8"))
        baseline = protocol["baseline"]
        yield fname, baseline.get("candidate_id", protocol["model_id"]), baseline["checkpoint_sha256"]


def _registered_bundles():
    models = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"]
    return {model["model_id"]: model.get("artifact_bundle") for model in models}


def test_v9_protocol_baselines_match_the_registered_checkpoints():
    bundles = _registered_bundles()
    unregistered = set()
    for fname, model_id, digest in _baselines():
        if model_id in bundles:
            assert bundles[model_id]["checkpoint_sha256"] == digest, fname
        else:
            unregistered.add(model_id)
    assert unregistered == {"ct_liver_tumour_segresnet_cpu_r1", "ct_pancreas_tumour_segresnet_cpu_r1"}


def test_v9_protocol_baseline_hashes_match_the_checkpoint_files():
    bundles = _registered_bundles()
    files = [(fname, digest, ROOT / (bundles[model_id]["checkpoint_path"] if model_id in bundles
                                     else f"artifacts/training/{model_id}/best.pt"))
             for fname, model_id, digest in _baselines()]
    require_private_path(*(path for _, _, path in files))
    for fname, digest, path in files:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, fname


def test_is_lower_is_better_metric_classification():
    for name in ("ece_temperature_scaled", "ece_10_bins", "brier", "brier_multiclass", "mae", "rmse"):
        assert v9.is_lower_is_better_metric(name) is True, name
    for name in ("accuracy", "macro_f1", "sensitivity", "specificity", "mean_case_macro_dice", "map_50_95"):
        assert v9.is_lower_is_better_metric(name) is False, name


def test_v9_strict_gt_98_threshold_rejects_exact_0_98():
    assert v9.is_strict_gt_98(0.9801) is True
    assert v9.is_strict_gt_98(0.98) is False
    assert v9.is_strict_gt_98(0.976) is False
    assert v9.is_strict_gt_98(None) is False


@pytest.fixture
def kidney_receipts(tmp_path):
    """Use only the published aggregate, a synthetic checkpoint and a temporary receipt."""
    run = tmp_path / "artifacts/training" / v9.KIDNEY_R2
    run.mkdir(parents=True)
    (run / "best.pt").write_bytes(b"synthetic ledger binding")
    digest = hashlib.sha256((run / "best.pt").read_bytes()).hexdigest()
    protocol_path = tmp_path / v9.KIDNEY_PROTOCOL
    protocol_path.parent.mkdir(parents=True)
    protocol = json.loads((ROOT / v9.KIDNEY_PROTOCOL).read_bytes())
    protocol_path.write_text(json.dumps(protocol), encoding="utf-8")
    result = json.loads((ROOT / v9.KIDNEY_RESULT).read_bytes())
    result["protocol"]["sha256"] = hashlib.sha256(protocol_path.read_bytes()).hexdigest()
    result["checkpoint_sha256_now"] = digest
    result["checkpoint"]["sha256"] = digest
    result_path = tmp_path / v9.KIDNEY_RESULT
    result_path.parent.mkdir(parents=True)
    result_path.write_text(json.dumps(result), encoding="utf-8")
    marker = {"best_epoch": result["selection"]["best_epoch"], "checkpoint_sha256": digest,
              "test_started_at": "2026-11-26T12:48:35+00:00"}
    (run / "test-started.json").write_text(json.dumps(marker), encoding="utf-8")
    kidney = result["kidney"]
    test = {"case_count": result["test"]["cases"], "patients": result["test"]["patients"], "metrics": {
        "mean_case_macro_dice": result["mean_case_macro_dice"],
        "per_structure": {"kidney": {"mean_dice": kidney["mean_case_dice"], "mean_dice_95ci": kidney["ci95"],
                                     "scored_cases": kidney["scored_cases"]},
                          "renal_tumour": result["renal_tumour_trainer_summary"]}}}
    execution = {"execution_status": "COMPLETE", "model_id": v9.KIDNEY_R2, "synthetic_test_fixture": False,
                 "dataset_id": "kits19-labels", "dataset_version": protocol["data"]["dataset_version"],
                 "checkpoint": {"sha256": digest}, "selection": result["selection"], "held_out_test": test,
                 "split_counts": {"test": test["patients"]},
                 "epochs": [{"epoch": i} for i in range(1, protocol["training"]["epochs"] + 1)]}
    (run / "execution.json").write_text(json.dumps(execution), encoding="utf-8")
    return run, result, execution


def test_kidney_uses_bound_published_aggregate(tmp_path, kidney_receipts):
    _, result, _ = kidney_receipts
    row = v9._kidney_candidate(tmp_path, read_log=False)
    assert row["functional_readiness"] == "COMPLETED_UNPROMOTED"
    assert row["scientific_readiness_v9"] == "TARGET_NOT_MET"
    assert row["protocol_gate_verdict"] == "MET_DECLARED_RESEARCH_GATE"
    assert row["current_candidate_metrics"]["held_out_tumour"] == result["renal_tumour_over_tumour_positive_patients"]["mean_case_dice"]
    assert row["remaining_gap_to_target"].startswith("-0.4062")
    assert result["checkpoint_sha256_now"] in row["checkpoint_identity"]


@pytest.mark.parametrize("fault", ["marker_absent", "checkpoint_changed", "wrong_epoch", "bad_denominator", "aggregate_mismatch"])
def test_kidney_withholds_results_for_unbound_completion(tmp_path, kidney_receipts, fault):
    run, _, execution = kidney_receipts
    if fault == "marker_absent":
        (run / "test-started.json").unlink()
    elif fault == "checkpoint_changed":
        (run / "best.pt").write_bytes(b"different synthetic checkpoint")
    elif fault == "wrong_epoch":
        execution["selection"]["best_epoch"] = 30
    elif fault == "bad_denominator":
        execution["held_out_test"]["patients"] = 31
    else:
        execution["held_out_test"]["metrics"]["per_structure"]["renal_tumour"]["mean_dice"] = 1
    (run / "execution.json").write_text(json.dumps(execution), encoding="utf-8")
    row = v9._kidney_candidate(tmp_path, read_log=False)
    assert row["functional_readiness"] == "RUN_EVIDENCE_UNVERIFIED"
    assert not row["current_candidate_metrics"]
    assert "protocol_gate_verdict" not in row


def test_kidney_missing_or_partial_run_does_not_invent_completion_or_liveness(tmp_path):
    row = v9._kidney_candidate(tmp_path, read_log=True)
    assert row["functional_readiness"] == "RUN_EVIDENCE_UNAVAILABLE" and not row["current_candidate_metrics"]
    run = tmp_path / "artifacts/training" / v9.KIDNEY_R2
    run.mkdir(parents=True)
    progress = {"epoch": 5, "validation_per_structure_dice": {"kidney": 0.80, "renal_tumour": 0.12}}
    run.with_suffix(".log").write_text(json.dumps(progress), encoding="utf-8")
    assert v9._kidney_candidate(tmp_path, read_log=True)["functional_readiness"] == "TRAINING_PROGRESS_RECORDED"
    assert not v9._kidney_candidate(tmp_path, read_log=False)["current_candidate_metrics"]
    (run / "execution.json").write_text(json.dumps({"model_id": v9.KIDNEY_R2, "execution_status": "RUNNING",
                                                   "epochs": [progress]}), encoding="utf-8")
    (run / "test-started.json").write_text("{}", encoding="utf-8")
    row = v9._kidney_candidate(tmp_path, read_log=True)
    assert row["functional_readiness"] == "LAST_REPORTED_RUNNING"
    assert row["current_candidate_metrics"] == {"val_ep5_kidney": 0.80, "val_ep5_tumour": 0.12}
    assert "start marker present" in row["split_separation"]
    assert row["remaining_gap_to_target"] == "UNMEASURED"


def test_build_v9_ledger_covers_registered_models_and_reports_checklist_evidence():
    models = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"]
    rights = json.loads((ROOT / "rights_registry/resources.json").read_text(encoding="utf-8"))["resources"]
    hist_before = (ROOT / "docs/research/MODEL_EVALUATION_LEDGER.json").read_bytes()

    payload = v9.build_v9_ledger(ROOT)
    assert payload["v9_summary"]["total_entries"] == 60
    assert payload["v9_summary"]["registered_entries"] == 47
    assert payload["v9_summary"]["unregistered_candidates"] == 7
    assert payload["v9_summary"]["queued_or_unbuilt_pathways"] == 6
    assert payload["historic_immutable_ledger"]["target_met_0_98"] == 0

    entry_ids = {e["entry_id"] for e in payload["entries"]}
    for m in models:
        assert m["model_id"] in entry_ids
    for entry in payload["entries"]:
        for fld in REQUIRED_V9_ENTRY_FIELDS:
            assert fld in entry, f"{entry['entry_id']} missing {fld}"
        assert entry["scientific_readiness_v9"] in v9.V9_SCIENTIFIC_STATUSES

    checklist = {item["id"]: item for item in payload["acceptance_checklist"]}
    assert len(checklist) == 11
    assert checklist[4]["status"] == "PARTIAL"
    assert "Four frozen BiomedBERT Phase 1 heads" in checklist[4]["evidence"]
    assert "literature evaluations below target" in checklist[4]["evidence"]
    assert "independent annotated cohort" in checklist[4]["blocker"]
    assert checklist[6]["status"] == "NOT_CONFIRMED"
    required_reviews = sum(record["approval_status"] == "REVIEW_REQUIRED" for record in rights)
    assert f"{required_reviews}/{len(rights)} rights registry records require review" in checklist[9]["blocker"]
    assert checklist[11]["status"] == "NOT_CONFIRMED"
    assert (ROOT / "docs/research/MODEL_EVALUATION_LEDGER.json").read_bytes() == hist_before

    by_id = {e["entry_id"]: e for e in payload["entries"]}
    assert by_id["blood_smear_malaria_cell_classifier"]["remaining_gap_to_target"].startswith("-0.0161")
    assert by_id["gi_kvasir_v2_classifier"]["remaining_gap_to_target"].startswith("-0.0541")
    assert by_id["ultrasound_fetal_plane_classifier"]["remaining_gap_to_target"].startswith("-0.0485")
    assert by_id["tabular_ckd_uci"]["remaining_gap_to_target"].startswith("-0.0276")
    assert by_id["tabular_breast_fna_uci"]["remaining_gap_to_target"].startswith("-0.0467")
    assert by_id["blood_smear_malaria_cell_classifier"]["calibration_or_error_metrics"]

    # Newly completed CPU & GPU candidates tracked cleanly alongside immutable registered baselines
    tb = by_id["cxr_tb_resnet18_cpu_r1"]
    assert tb["entry_kind"] == "UNREGISTERED_CANDIDATE"
    assert tb["functional_readiness"] == "COMPLETED_UNPROMOTED"
    assert tb["checkpoint_identity"].startswith("157e261ce1d5b94f")
    assert tb["current_candidate_metrics"]["held_out_auroc"] == 0.9469

    nerve = by_id["nerve_median_us_unet_cpu_r1"]
    assert nerve["entry_kind"] == "UNREGISTERED_CANDIDATE"
    assert nerve["functional_readiness"] == "COMPLETED_UNPROMOTED"
    assert nerve["checkpoint_identity"].startswith("ebaac073e7496cbe")
    assert nerve["current_candidate_metrics"]["held_out_mean_dice"] == 0.7286

    mal = by_id["malaria_imagenet_gpu_v1_candidate"]
    assert mal["entry_kind"] == "UNREGISTERED_CANDIDATE"
    assert mal["functional_readiness"] == "COMPLETED_UNPROMOTED"
    assert mal["checkpoint_identity"].startswith("c22e00a5ba28ba80")
    assert mal["current_candidate_metrics"]["held_out_accuracy"] == 0.9624

    for entry in payload["entries"]:
        assert "Adapter-only NLP/runtime or baseline vision classifier" not in entry["root_causes"]

    md = v9.render_markdown(payload)
    assert "## V9 Final Acceptance Checklist" in md
    assert "Complete 60-Entry Improvement Matrix" in md


def test_registered_entries_report_the_metrics_of_the_served_checkpoint():
    """A superseded checkpoint's report must never be shown beside the hash of the checkpoint that replaced it."""
    models = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"]
    by_id = {row["entry_id"]: row for row in v9.build_v9_ledger(ROOT, read_val_from_kidney_log=False)["entries"]}
    checked = 0
    for model in models:
        bundle = model.get("artifact_bundle") or {}
        report = ROOT / (bundle.get("evaluation_report_path") or "missing")
        metrics = json.loads(report.read_text(encoding="utf-8")).get("metrics") if report.suffix == ".json" and report.is_file() else None
        shown = by_id[model["model_id"]]["current_candidate_metrics"]
        for name in {"auroc", "sensitivity", "specificity", "accuracy", "macro_f1"} & set(metrics or {}) & set(shown):
            assert shown[name] == round(metrics[name], 4), (model["model_id"], name)
            checked += 1
    assert checked >= 40
    assert by_id["tabular_heart_disease_uci"]["current_candidate_metrics"]["auroc"] == 0.8995


def test_every_entry_states_feasibility_and_acceptance_criteria():
    entries = v9.build_v9_ledger(ROOT, read_val_from_kidney_log=False)["entries"]
    assert all(row["feasibility"] and row["acceptance_criteria"] for row in entries)
    by_id = {row["entry_id"]: row for row in entries}
    # An error-free exact 95% interval clears 0.98 only from 183 cases.
    assert v9.MIN_CASES_FOR_INTERVAL_SUPPORT == 183 and 0.025 ** (1 / 183) > 0.98 > 0.025 ** (1 / 182)
    assert "57 test cases" in by_id["tabular_ckd_uci"]["feasibility"] and "183" in by_id["tabular_ckd_uci"]["feasibility"]
    tabular = [row["root_causes"] for row in entries if row["entry_id"].startswith("tabular_")]
    assert len(set(tabular)) == len(tabular) == 9, "each tabular model needs its own recorded failure"
