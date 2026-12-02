"""Known limitations of ml_training/model_monitoring.py, pinned as characterization tests (synthetic data only).

These tests do not assert desirable behaviour. They record what the module does today, so the separate privacy review
(docs/research/MONITORING_PRIVACY_REVIEW_INPUT_2026-11-22.md) works from facts, and a future fix must update the review
along with the test. Monitoring stays disabled and unconnected to user uploads.
"""
import json
import shutil

import numpy as np
import pytest

from ml_training import model_lifecycle as lc
from ml_training import model_monitoring as mm

SHA = {name: (name * 64)[:64] for name in "abcde"}


def reference_for(rows, envelopes=None):
    return mm.build_reference("model_x", checkpoint_sha256=SHA["d"], rows=rows, source_split="train", source_manifest_sha256=SHA["a"],
                              envelopes=envelopes or {})


# ---- identifier detection and opt-in allow-list / numeric-ID / small-count controls ----------------------------------
@pytest.mark.parametrize("name", ["patient_id", "PatientID", "PATIENTID", "mrn", "uhid", "aadhaar_no", "phone", "mobile_no", "email",
                                  "date_of_birth", "dob", "admission_date", "accession_number", "file_name", "image_path", "ip_address",
                                  "first_name", "postcode", "pincode", "ssn", "passport_no",
                                  "pid", "subject_no", "nhs_number", "abha_number", "case_no", "encounter", "record_number", "visit_no",
                                  "serial", "pin"])
def test_identifier_names_that_are_refused(name):
    assert mm.looks_like_identifier(name)


@pytest.mark.parametrize("name", ["x1", "col_a", "f_01"])
def test_known_limitation_neutral_names_require_allowlist_or_numeric_id_guard(name):
    assert not mm.looks_like_identifier(name)


def test_known_limitation_a_numeric_identifier_under_a_neutral_name_is_accepted_without_opt_in_guards():
    identifiers = np.arange(100001, 100301, dtype=float)  # 300 unique sequential numbers, the shape of a record number
    reference = reference_for([{"x1": value} for value in identifiers])["features"]["x1"]
    assert reference["observed"] == 300 and min(reference["counts"]) >= mm.MIN_CELL
    assert 100001 < reference["edges"][0] < reference["edges"][-1] < 100300  # the deciles reveal the identifier range


def test_opt_in_allowlist_and_numeric_identifier_guard_block_neutral_name_ids():
    identifiers = np.arange(100001, 100301, dtype=float)
    rows = [{"x1": float(value)} for value in identifiers]
    with pytest.raises(mm.MonitoringRefused) as allow_err:
        mm.build_reference("model_x", checkpoint_sha256=SHA["d"], rows=rows, source_split="train",
                           source_manifest_sha256=SHA["a"], allowed_features={"age_years"})
    assert allow_err.value.code == "FEATURE_NOT_IN_ALLOWLIST" and "x1" not in str(allow_err.value)
    with pytest.raises(mm.MonitoringRefused) as num_err:
        mm.build_reference("model_x", checkpoint_sha256=SHA["d"], rows=rows, source_split="train",
                           source_manifest_sha256=SHA["a"], reject_id_like_integers=True)
    assert num_err.value.code == "NUMERIC_IDENTIFIER_SUSPECTED"


def test_allowed_features_for_model_reads_registered_envelope_and_image_summary():
    assert mm.allowed_features_for_model("gi_kvasir_v2_classifier") == mm.IMAGE_SUMMARY_FEATURES
    heart_features = mm.allowed_features_for_model("tabular_heart_disease_uci")
    assert "age" in heart_features and "chol" in heart_features and "patient_id" not in heart_features


# ---- what the reference and the reports can reveal -------------------------------------------------------------------
def test_known_limitation_a_decile_edge_can_equal_an_individual_observed_value():
    values = np.arange(1, 202, dtype=float) * 1.5  # n = 201: (n - 1) * q is an integer for every decile
    edges = reference_for([{"value": v} for v in values])["features"]["value"]["edges"]
    assert set(edges) <= set(values.tolist())  # every edge is one person's exact value (6 significant digits keep it exact)


def test_small_cells_are_merged_in_references_and_opt_in_suppression_masks_singling_out_window_shares():
    rng = np.random.default_rng(1)
    rows = [{"age_years": float(v)} for v in rng.normal(55, 10, 400)]
    rows += [{"age_years": 99.0} for _ in range(3)]  # three very old people: below the minimum cell
    reference = reference_for(rows, {"age_years": [0, 95]})
    assert min(reference["features"]["age_years"]["counts"]) >= mm.MIN_CELL
    registered = {**reference, "version": 1, "registered_utc": "2026-11-22T00:00:00+00:00"}  # as the store would register it
    registered["record_sha256"] = mm._sha(mm._canonical(registered))
    window = [{"age_years": float(v)} for v in rng.normal(55, 10, 499)] + [{"age_years": 101.0}]
    # Default behaviour remains pinned as characterization of L4:
    report = mm.drift_report(registered, window, checkpoint_sha256=SHA["d"])
    assert report["features"]["age_years"]["out_of_envelope_share"] == 0.002  # = exactly one input in this window
    # Opt-in small-count suppression masks counts < MIN_CELL while preserving the OUT_OF_ENVELOPE_INPUTS flag:
    suppressed = mm.drift_report(registered, window, checkpoint_sha256=SHA["d"], suppress_small_counts=True)
    feat = suppressed["features"]["age_years"]
    assert feat["out_of_envelope_share"] is None and feat["out_of_envelope_suppressed"] == f"<{mm.MIN_CELL}"
    assert "OUT_OF_ENVELOPE_INPUTS" in feat["reasons"]


def test_known_limitation_reference_provenance_is_asserted_by_the_caller_not_verified():
    rows = [{"value": float(v)} for v in range(250)]
    first = mm.build_reference("model_x", checkpoint_sha256=SHA["d"], rows=rows, source_split="train", source_manifest_sha256=SHA["a"])
    second = mm.build_reference("model_x", checkpoint_sha256=SHA["d"], rows=rows, source_split="validation", source_manifest_sha256=SHA["b"])
    assert first["features"] == second["features"]  # same rows, any declared split and manifest: nothing ties them to the data


def test_known_limitation_duplicated_rows_are_not_detected_in_a_reference():
    rows = [{"value": float(v)} for v in range(50)] * 5  # 50 people repeated five times pass the 200-value minimum
    assert reference_for(rows)["features"]["value"]["observed"] == 250


# ---- rollback and audit guarantees, and their limits ------------------------------------------------------------------
def test_known_limitation_a_wholly_replaced_store_still_verifies(tmp_path):
    store = mm.MonitoringStore(tmp_path / "original")
    store.register_reference(reference_for([{"value": float(v)} for v in range(250)]), actor="agent:test")
    replacement = mm.MonitoringStore(tmp_path / "replacement")
    replacement.register_reference(reference_for([{"value": float(v) * 2} for v in range(250)]), actor="agent:test")
    shutil.rmtree(store.directory)
    shutil.copytree(replacement.directory, store.directory)
    assert store.verify_chain()  # the chain proves internal consistency, not that this is the store that was written


def test_rollback_restores_only_the_research_pointer_and_never_touches_serving(tmp_path):
    registry = lc.SERVING_REGISTRY_DIR / "models.json"
    before = registry.read_bytes() if registry.is_file() else None
    store = lc.LifecycleStore(tmp_path / "lifecycle")
    pointer = {"schema": "medtwin.research-champion.v1", "model_id": "model_x", "candidate_id": "cand-1", "previous": {"candidate_id": "cand-0"}}
    (store.directory / "champions").mkdir(parents=True)
    (store.directory / "champions" / "model_x.json").write_text(json.dumps(pointer), encoding="utf-8")
    store._restore_champion({"model_id": "model_x", "candidate_id": "cand-1"})
    assert store.champion("model_x") == {"candidate_id": "cand-0"}
    with pytest.raises(lc.LifecycleRefused, match="ROLLBACK_TARGET_IS_NOT_THE_CURRENT_CHAMPION"):
        store._restore_champion({"model_id": "model_x", "candidate_id": "cand-1"})
    assert (registry.read_bytes() if registry.is_file() else None) == before
