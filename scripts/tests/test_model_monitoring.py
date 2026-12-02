"""ml_training/model_monitoring.py: disabled-by-default drift and shadow records (synthetic inputs only, no patient data)."""
import hashlib
import json

import numpy as np
import pytest

from ml_training import model_lifecycle as lc
from ml_training import model_monitoring as mm

SHA = {name: (name * 64)[:64] for name in "abcdef0"}
MODEL = "model_x"
ACTOR = "agent:controller"
DATA = {"rights_verified": True, "rights_ids": ["fixture-rights"], "phi_training_allowed": False, "uses_user_uploads": False,
        "train_manifest_sha256": SHA["a"], "validation_manifest_sha256": SHA["b"], "test_manifest_sha256": SHA["c"], "patient_disjoint": True}


def rows(n, seed, shift=0.0):
    rng = np.random.default_rng(seed)
    return [{"age_years": float(age), "creatinine": float(value)} for age, value in zip(rng.normal(55 + shift, 10, n), rng.lognormal(0, 0.3, n))]


def build(data=None, **change):
    arguments = {"checkpoint_sha256": SHA["d"], "rows": rows(2000, 1) if data is None else data, "source_split": "train",
                 "source_manifest_sha256": SHA["a"], "envelopes": {"age_years": [0, 120]}, **change}
    return mm.build_reference(MODEL, **arguments)


def plan(plan_id="plan-1", **change):
    arguments = {"model_id": MODEL, "metric": "per-case Dice", "higher_is_better": True, "margin": 0.0, "cohort_kind": "validation", "seed": 11, **change}
    return mm.comparison_plan(plan_id, **arguments)


def scores(kind, n=200):
    rng = np.random.default_rng(7)
    current = rng.uniform(0.4, 0.8, n)
    candidate = {"better": current + 0.05 + rng.normal(0, 0.02, n), "worse": current - 0.05 + rng.normal(0, 0.02, n),
                 "same": current.copy(), "slightly": current + 0.005 + rng.normal(0, 0.005, n), "noisy": current + rng.normal(0, 0.2, n)}[kind]
    return current.tolist(), candidate.tolist()


def enable(store):
    store.directory.mkdir(parents=True, exist_ok=True)
    (store.directory / "policy.json").write_text(json.dumps({"enabled": True}), encoding="utf-8")


def longest_list(value):
    if isinstance(value, dict):
        return max((longest_list(item) for item in value.values()), default=0)
    if isinstance(value, list):
        return max([len(value)] + [longest_list(item) for item in value])
    return 0


@pytest.fixture
def store(tmp_path):
    return mm.MonitoringStore(tmp_path / "monitoring")


@pytest.fixture
def reference(store):
    return store.register_reference(build(), actor=ACTOR)


# ---- policy and boundaries -------------------------------------------------------------------------------------------
def test_the_policy_is_disabled_by_default_and_cannot_store_raw_inputs_or_steer_serving(store):
    assert store.policy() == mm.DEFAULT_POLICY and mm.DEFAULT_POLICY["enabled"] is False
    store.directory.mkdir(parents=True)
    for change, code in (({"store_raw_inputs": True}, "POLICY_RAW_INPUT_STORAGE_NOT_PERMITTED"),
                         ({"influence_serving": True}, "POLICY_SERVING_INFLUENCE_NOT_PERMITTED")):
        (store.directory / "policy.json").write_text(json.dumps({"enabled": True, **change}), encoding="utf-8")
        with pytest.raises(mm.MonitoringRefused) as refused:
            store.policy()
        assert refused.value.code == code


def test_the_store_may_not_live_in_the_serving_registry():
    with pytest.raises(mm.MonitoringRefused, match="STORE_INSIDE_SERVING_REGISTRY"):
        mm.MonitoringStore(lc.SERVING_REGISTRY_DIR / "monitoring")


def test_nothing_in_the_serving_backend_imports_monitoring_or_the_lifecycle():
    importers = [path.relative_to(mm.ROOT).as_posix() for path in (mm.ROOT / "backend" / "app").rglob("*.py")
                 if "model_monitoring" in path.read_text(encoding="utf-8", errors="replace")
                 or "model_lifecycle" in path.read_text(encoding="utf-8", errors="replace")]
    assert importers == []


def test_drift_and_shadow_results_are_not_recorded_while_disabled(store, reference):
    registered = store.register_plan(plan(), actor=ACTOR)  # metadata may be declared while disabled
    report = mm.drift_report(reference, rows(500, 2), checkpoint_sha256=SHA["d"])
    with pytest.raises(mm.MonitoringRefused, match="MONITORING_DISABLED"):
        store.record_drift(report, actor=ACTOR)
    current, candidate = scores("better")
    record = mm.shadow_record(registered, mm.compare_paired(registered, current, candidate), current_checkpoint_sha256=SHA["d"],
                              candidate_checkpoint_sha256=SHA["e"], cohort_manifest_sha256=SHA["b"], influenced_users=False,
                              served_outputs_from="current")
    with pytest.raises(mm.MonitoringRefused, match="MONITORING_DISABLED"):
        store.record_shadow(record, actor=ACTOR)
    assert [event["action"] for event in store.events()] == ["REGISTER_REFERENCE", "REGISTER_PLAN"]


# ---- privacy and malformed inputs ------------------------------------------------------------------------------------
@pytest.mark.parametrize("field", ["patient_id", "PatientName", "patientId", "mrn", "phone_number", "date_of_birth", "image_id",
                                   "home_address", "email", "uhid", "inpatient_number"])
def test_identifier_like_fields_are_refused_before_anything_is_computed(store, reference, field):
    window = [{**row, field: 1.0} for row in rows(100, 2)]
    for call in (lambda: build(window), lambda: mm.drift_report(reference, window, checkpoint_sha256=SHA["d"])):
        with pytest.raises(mm.MonitoringRefused) as refused:
            call()
        assert refused.value.code == "IDENTIFIER_FIELD_REFUSED" and field not in str(refused.value)
    assert len(store.events()) == 1


def test_clinical_feature_names_are_not_mistaken_for_identifiers():
    assert not any(mm.looks_like_identifier(name) for name in ("age_years", "creatinine", "birth_weight_g", "lipid_ratio", "intensity_p99",
                                                                "ejection_fraction", "voxel_spacing_mm"))


@pytest.mark.parametrize("window, code", [
    ([], "ROWS_MALFORMED"),
    (["age_years"], "ROWS_MALFORMED"),
    ([{"age_years": "62"}], "VALUE_NOT_NUMERIC"),
    ([{"age_years": True}], "VALUE_NOT_NUMERIC"),
    ([{"age_years": float("nan")}], "VALUE_NOT_FINITE"),
    ([{"age_years": float("inf")}], "VALUE_NOT_FINITE"),
    ([{"1age": 3.0}], "FEATURE_NAME_INVALID"),
    ([{3: 1.0}], "FEATURE_NAME_INVALID"),
])
def test_malformed_inputs_are_refused(reference, window, code):
    with pytest.raises(mm.MonitoringRefused) as refused:
        mm.drift_report(reference, window, checkpoint_sha256=SHA["d"])
    assert refused.value.code == code


@pytest.mark.parametrize("change, code", [
    ({"data": rows(199, 1)}, "REFERENCE_TOO_SMALL"),
    ({"data": [{"creatinine": None if i % 2 else 1.0 + i / 300} for i in range(300)], "envelopes": {}}, "REFERENCE_TOO_SMALL"),
    ({"source_split": "test"}, "REFERENCE_SPLIT_REFUSED"),
    ({"envelopes": {"age_years": [120, 0]}}, "ENVELOPE_INVALID"),
    ({"envelopes": {"weight_kg": [0, 300]}}, "ENVELOPE_INVALID"),
    ({"checkpoint_sha256": "not-a-hash"}, "SHA256_REQUIRED"),
])
def test_a_reference_needs_support_training_or_validation_data_and_a_valid_envelope(change, code):
    with pytest.raises(mm.MonitoringRefused) as refused:
        build(**change)
    assert refused.value.code == code


def test_a_reference_holds_aggregates_only_and_no_small_cells():
    small, large = build(rows(200, 1)), build(rows(20000, 1))
    for reference in (small, large):
        for feature in reference["features"].values():
            assert len(feature["counts"]) <= 10 and len(feature["edges"]) == len(feature["counts"]) - 1
            assert min(feature["counts"]) >= mm.MIN_CELL
    assert abs(len(json.dumps(large)) - len(json.dumps(small))) < 200  # the record does not grow with the number of rows
    rare = build([{"smoker": 1.0 if index < 4 else 0.0} for index in range(200)], envelopes={})["features"]["smoker"]
    assert rare["counts"] == [200] and rare["edges"] == []  # a bin of four people is merged away


def test_records_hold_no_rows_scores_or_group_keys(store, reference):
    report = mm.drift_report(reference, rows(5000, 2), checkpoint_sha256=SHA["d"])
    registered = store.register_plan(plan(), actor=ACTOR)
    current, candidate = scores("better")
    groups = [f"opaque-group-{index // 2:04d}" for index in range(len(current))]
    record = mm.shadow_record(registered, mm.compare_paired(registered, current, candidate, groups), current_checkpoint_sha256=SHA["d"],
                              candidate_checkpoint_sha256=SHA["e"], cohort_manifest_sha256=SHA["b"], influenced_users=False,
                              served_outputs_from="current")
    assert longest_list(report) <= 3 and longest_list(record) == 0
    assert "opaque-group" not in json.dumps(record) and record["cohort"]["n_groups"] == 100


def test_image_input_summary_returns_statistics_not_pixels():
    image = np.random.default_rng(3).integers(0, 255, size=(64, 48)).astype(float)
    summary = mm.image_input_summary(image)
    assert set(summary) == {"height", "width", "channels", "intensity_mean", "intensity_std", "intensity_p01", "intensity_p99"}
    assert (summary["height"], summary["width"], summary["channels"]) == (64, 48, 1) and longest_list(summary) == 0
    for bad, code in ((np.zeros(5), "IMAGE_SHAPE_INVALID"), (np.full((4, 4), np.nan), "VALUE_NOT_FINITE")):
        with pytest.raises(mm.MonitoringRefused) as refused:
            mm.image_input_summary(bad)
        assert refused.value.code == code


# ---- drift -----------------------------------------------------------------------------------------------------------
def test_a_window_like_the_reference_shows_no_drift_and_a_shifted_one_is_detected(reference):
    same = mm.drift_report(reference, rows(500, 2), checkpoint_sha256=SHA["d"])
    assert same["status"] == "NO_DRIFT_DETECTED" and all(feature["psi"] < 0.10 for feature in same["features"].values())
    assert same["accuracy_established"] is False and mm.review_advice(same)["advice"] == "NONE"
    shifted = mm.drift_report(reference, rows(500, 3, shift=10.0), checkpoint_sha256=SHA["d"])  # one standard deviation older
    assert shifted["status"] == "DRIFT_DETECTED" and shifted["features"]["age_years"]["reasons"] == ["PSI_DRIFT"]
    assert shifted["features"]["creatinine"]["status"] == "STABLE"
    assert mm.review_advice(shifted) == {"advice": "HUMAN_REVIEW_CONSIDER_ROLLBACK", "automatic_action": "NONE", "accuracy_established": False}


def test_out_of_distribution_inputs_are_flagged(reference):
    window = rows(500, 2)
    window[0]["age_years"] = 150.0
    one = mm.drift_report(reference, window, checkpoint_sha256=SHA["d"])
    age = one["features"]["age_years"]
    assert one["status"] == "DRIFT_SUSPECTED" and age["status"] == "SUSPECTED" and "OUT_OF_ENVELOPE_INPUTS" in age["reasons"]
    assert age["out_of_envelope_share"] == 0.002
    for row in window[:50]:
        row["age_years"] = 150.0
    many = mm.drift_report(reference, window, checkpoint_sha256=SHA["d"])
    assert many["status"] == "DRIFT_DETECTED" and "OUT_OF_ENVELOPE_DRIFT" in many["features"]["age_years"]["reasons"]


def test_missing_inputs_small_windows_and_absent_features(reference):
    small = mm.drift_report(reference, rows(40, 2), checkpoint_sha256=SHA["d"])
    assert small["status"] == "INSUFFICIENT_SAMPLES" and small["features"] == {}
    assert mm.review_advice(small)["advice"] == "COLLECT_MORE_INPUTS"
    window = rows(500, 2)
    for row in window[:150]:
        row["creatinine"] = None
    partly = mm.drift_report(reference, window, checkpoint_sha256=SHA["d"])
    assert partly["status"] == "DRIFT_SUSPECTED" and partly["features"]["creatinine"]["reasons"] == ["MISSINGNESS_SHIFT"]
    assert partly["features"]["creatinine"]["missing_shift"] == 0.3
    for row in window[:470]:
        row["creatinine"] = None
    sparse = mm.drift_report(reference, window, checkpoint_sha256=SHA["d"])["features"]["creatinine"]
    assert sparse["status"] == "SUSPECTED" and sparse["reasons"] == ["TOO_FEW_OBSERVED_VALUES", "MISSINGNESS_SHIFT"] and sparse["psi"] is None
    absent = mm.drift_report(reference, [{"age_years": row["age_years"]} for row in rows(500, 2)], checkpoint_sha256=SHA["d"])
    assert absent["status"] == "DRIFT_DETECTED" and absent["features"]["creatinine"]["reasons"] == ["NO_OBSERVED_VALUES"]


def test_an_incompatible_reference_is_reported_not_compared(reference):
    def reasons(ref, window=None, checkpoint=SHA["d"]):
        report = mm.drift_report(ref, window or rows(500, 2), checkpoint_sha256=checkpoint)
        assert report["status"] == "INCOMPATIBLE_REFERENCE" and report["features"] == {}
        assert mm.review_advice(report)["advice"] == "REBUILD_REFERENCE"
        return report["reasons"]

    assert reasons(reference, checkpoint=SHA["e"]) == ["CHECKPOINT_CHANGED"]
    assert reasons(reference, [{**row, "heart_rate": 70.0} for row in rows(500, 2)]) == ["FEATURES_NOT_IN_REFERENCE: heart_rate"]
    assert reasons(build()) == ["REFERENCE_NOT_REGISTERED_OR_EDITED"]
    edited = json.loads(json.dumps(reference))
    edited["features"]["age_years"]["counts"][0] += 1
    assert reasons(edited) == ["REFERENCE_NOT_REGISTERED_OR_EDITED"]


def test_references_reports_and_comparisons_are_deterministic(reference):
    assert build() == build()
    assert mm.drift_report(reference, rows(500, 3, 4.0), checkpoint_sha256=SHA["d"]) == mm.drift_report(reference, rows(500, 3, 4.0), checkpoint_sha256=SHA["d"])
    declared = plan()
    current, candidate = scores("noisy")
    assert mm.compare_paired(declared, current, candidate) == mm.compare_paired(declared, current, candidate)


def test_reference_versions_are_append_only_and_edits_are_detected(store, reference):
    second = store.register_reference(build(rows(2000, 5)), actor=ACTOR)
    assert store.reference_versions(MODEL) == [1, 2] and store.reference(MODEL)["version"] == 2 and store.reference(MODEL, 1) == reference
    with pytest.raises(mm.MonitoringRefused, match="REFERENCE_INVALID"):
        store.register_reference(second, actor=ACTOR)
    path = store.directory / "references" / MODEL / "v0001.json"
    edited = json.loads(path.read_text(encoding="utf-8"))
    edited["features"]["age_years"]["counts"][0] += 1
    path.write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(mm.MonitoringRefused, match="RECORD_TAMPERED"):
        store.reference(MODEL, 1)
    assert store.verify_chain() and [event["sequence"] for event in store.events()] == [1, 2]
    log = store.directory / "audit.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[0])
    event["actor"] = "human:someone-else"
    lines[0] = json.dumps(event, sort_keys=True, separators=(",", ":"))
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert store.verify_chain() is False


# ---- candidate versus current ----------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind, change, expected", [
    ("better", {}, "IMPROVED"),
    ("worse", {}, "REGRESSED"),
    ("same", {}, "NOT_IMPROVED"),
    ("slightly", {"margin": 0.02}, "NOT_IMPROVED"),
    ("noisy", {}, "INCONCLUSIVE"),
])
def test_paired_comparison_outcomes(kind, change, expected):
    current, candidate = scores(kind)
    result = mm.compare_paired(plan(**change), current, candidate)
    assert result["status"] == expected and result["n_cases"] == 200 and result["interval"]["resamples"] == 2000
    if expected == "IMPROVED":
        assert result["interval"]["low"] > 0 and result["difference"] == pytest.approx(0.05, abs=0.01)


def test_lower_is_better_metrics_and_too_few_groups():
    current, candidate = scores("better")
    errors = mm.compare_paired(plan(higher_is_better=False, metric="absolute error"), candidate, current)  # the candidate errs less
    assert errors["status"] == "IMPROVED" and errors["difference"] > 0
    few = mm.compare_paired(plan(), current, candidate, groups=[index % 5 for index in range(len(current))])
    assert few["status"] == "INSUFFICIENT_SAMPLES" and few["n_groups"] == 5 and few["interval"] is None


@pytest.mark.parametrize("current, candidate, groups, code", [
    ([], [], None, "SCORES_INVALID"),
    ([0.5, 0.6], [0.5], None, "SCORES_INVALID"),
    ([0.5, None], [0.5, 0.6], None, "SCORES_INVALID"),
    ([0.5, float("nan")], [0.5, 0.6], None, "VALUE_NOT_FINITE"),
    ([0.5, 0.6], [0.5, 0.6], ["a"], "GROUPS_INVALID"),
    ([0.5, 0.6], [0.5, 0.6], ["a", 1], "GROUPS_INVALID"),
])
def test_missing_or_malformed_scores_are_refused(current, candidate, groups, code):
    with pytest.raises(mm.MonitoringRefused) as refused:
        mm.compare_paired(plan(), current, candidate, groups)
    assert refused.value.code == code


def test_the_group_bootstrap_matches_the_trainers_bootstrap():
    from ml_training.common import bootstrap_ci

    differences = np.random.default_rng(5).normal(0.02, 0.1, 300)
    groups = np.asarray([f"g{index // 3:03d}" for index in range(300)])
    codes = np.unique(groups, return_inverse=True)[1].ravel()
    low, high = mm._group_bootstrap(differences, codes, resamples=2000, seed=11, confidence=0.95)
    expected = bootstrap_ci(lambda index: float(differences[index].mean()), len(differences), groups, rounds=2000, seed=11)
    assert low == pytest.approx(expected["low"], abs=1e-12) and high == pytest.approx(expected["high"], abs=1e-12)


@pytest.mark.parametrize("change, code", [
    ({"cohort_kind": "test"}, "COHORT_NOT_FOR_COMPARISON"),
    ({"margin": -0.1}, "PLAN_INVALID"),
    ({"resamples": 100}, "PLAN_INVALID"),
    ({"confidence": 1.0}, "PLAN_INVALID"),
    ({"min_groups": 3}, "PLAN_INVALID"),
    ({"seed": True}, "PLAN_INVALID"),
])
def test_a_comparison_plan_is_validated_and_the_frozen_test_is_refused(change, code):
    with pytest.raises(mm.MonitoringRefused) as refused:
        plan(**change)
    assert refused.value.code == code


def test_a_plan_edited_after_declaration_is_refused():
    edited = {**plan(), "margin": 0.5}
    current, candidate = scores("better")
    with pytest.raises(mm.MonitoringRefused, match="PLAN_INVALID"):
        mm.compare_paired(edited, current, candidate)


# ---- shadow ----------------------------------------------------------------------------------------------------------
def shadow(declared, kind="better", **change):
    current, candidate = scores(kind)
    arguments = {"current_checkpoint_sha256": SHA["d"], "candidate_checkpoint_sha256": SHA["e"], "cohort_manifest_sha256": SHA["b"],
                 "influenced_users": False, "served_outputs_from": "current", **change}
    return mm.shadow_record(declared, mm.compare_paired(declared, current, candidate), **arguments)


@pytest.mark.parametrize("change, code", [
    ({"influenced_users": True}, "SHADOW_INFLUENCED_USERS"),
    ({"served_outputs_from": "candidate"}, "SHADOW_SERVED_CANDIDATE"),
    ({"candidate_checkpoint_sha256": SHA["d"]}, "SAME_CHECKPOINT"),
    ({"cohort_manifest_sha256": "missing"}, "SHA256_REQUIRED"),
])
def test_a_shadow_record_refuses_user_influence_candidate_serving_and_the_same_model(change, code):
    with pytest.raises(mm.MonitoringRefused) as refused:
        shadow(plan(), **change)
    assert refused.value.code == code


def test_a_comparison_from_another_plan_cannot_back_a_shadow_record():
    current, candidate = scores("better")
    other = mm.compare_paired(plan("plan-2", margin=0.01), current, candidate)
    with pytest.raises(mm.MonitoringRefused, match="COMPARISON_NOT_FROM_THIS_PLAN"):
        mm.shadow_record(plan(), other, current_checkpoint_sha256=SHA["d"], candidate_checkpoint_sha256=SHA["e"],
                         cohort_manifest_sha256=SHA["b"], influenced_users=False, served_outputs_from="current")


def test_a_shadow_result_needs_its_preregistered_unchanged_plan_and_is_recorded_once(store):
    enable(store)
    with pytest.raises(mm.MonitoringRefused, match="PLAN_NOT_PREREGISTERED"):
        store.record_shadow(shadow(plan()), actor=ACTOR)
    store.register_plan(plan(), actor=ACTOR)
    with pytest.raises(mm.MonitoringRefused, match="PLAN_CHANGED_AFTER_REGISTRATION"):
        store.record_shadow(shadow(plan(margin=0.03)), actor=ACTOR)
    stored = store.record_shadow(shadow(plan()), actor=ACTOR)
    assert stored["comparison"]["status"] == "IMPROVED" and stored["influenced_users"] is False
    with pytest.raises(mm.MonitoringRefused, match="SHADOW_ALREADY_RECORDED"):
        store.record_shadow(shadow(plan(), kind="noisy"), actor=ACTOR)
    assert [event["action"] for event in store.events()] == ["REGISTER_PLAN", "RECORD_SHADOW"] and store.verify_chain()


# ---- end to end: shadow evidence, human promotion, drift, human rollback ---------------------------------------------
def step(lifecycle, cid, target, evidence=None, key=None, actor=ACTOR):
    record = lifecycle.record(cid)
    return lifecycle.transition(cid, target, expected_version=record["version"], actor=actor, reason="fixture",
                                idempotency_key=key or f"{cid}-{target}", evidence=evidence or {})


def promote_through_shadow(lifecycle, monitoring, cid, candidate_sha):
    lifecycle.propose(cid, model_id=MODEL, base_checkpoint_sha256=SHA["d"], actor=ACTOR, reason="fixture")
    for target, evidence in (("DATA_ELIGIBLE", DATA), ("BASELINED", {"predeclared_metrics": ["dice"], "baseline_metrics": {"dice": 0.7}}),
                             ("CANDIDATE_TRAINING", {"training_approval_id": "fixture-approval", "resource_admission": "ADMIT"}),
                             ("CANDIDATE_VALIDATED", {"candidate_sha256": candidate_sha, "validation_metrics": {"dice": 0.8}}),
                             ("FROZEN_EVALUATION_PENDING", {}), ("EVALUATED", {"test_metrics": {"dice": 0.79}}),
                             ("SHADOW_ELIGIBLE", {"predeclared_thresholds_met": True})):
        step(lifecycle, cid, target, evidence)
    declared = monitoring.register_plan(plan(f"plan-{cid}"), actor=ACTOR)
    stored = monitoring.record_shadow(shadow(declared, candidate_checkpoint_sha256=candidate_sha), actor=ACTOR)
    with pytest.raises(mm.MonitoringRefused, match="SHADOW_RECORD_IS_FOR_ANOTHER_CANDIDATE"):
        mm.lifecycle_evidence(stored, {**lifecycle.record(cid), "model_id": "other_model"})
    evidence = mm.lifecycle_evidence(stored, lifecycle.record(cid))
    assert evidence["suggested_lifecycle_state"] == "SHADOW_EVALUATED" and evidence["shadow_influenced_users"] is False
    step(lifecycle, cid, "SHADOW_EVALUATED", evidence)
    step(lifecycle, cid, "AWAITING_HUMAN_APPROVAL")
    approval = {"actor": "human:project-owner", "candidate_id": cid, "model_id": MODEL, "candidate_sha256": candidate_sha,
                "decision": "APPROVE_RESEARCH_PROMOTION"}
    step(lifecycle, cid, "RESEARCH_PROMOTED", {"approval": approval})
    return step(lifecycle, cid, "MONITORED")


def test_drift_never_acts_and_a_human_rollback_restores_the_previous_champion_exactly(tmp_path):
    registry = lc.SERVING_REGISTRY_DIR / "models.json"
    registry_before = hashlib.sha256(registry.read_bytes()).hexdigest() if registry.is_file() else None
    lifecycle, monitoring = lc.LifecycleStore(tmp_path / "lifecycle"), mm.MonitoringStore(tmp_path / "monitoring")
    for store in (lifecycle, monitoring):
        enable(store)
    promote_through_shadow(lifecycle, monitoring, "cand-0", SHA["0"])
    champion_path = lifecycle.directory / "champions" / f"{MODEL}.json"
    before = champion_path.read_bytes()
    promote_through_shadow(lifecycle, monitoring, "cand-1", SHA["e"])
    assert lifecycle.champion(MODEL)["candidate_id"] == "cand-1"

    reference = monitoring.register_reference(build(checkpoint_sha256=SHA["e"]), actor=ACTOR)
    report = mm.drift_report(reference, rows(500, 3, shift=10.0), checkpoint_sha256=SHA["e"])
    monitoring.record_drift(report, actor=ACTOR)
    assert report["status"] == "DRIFT_DETECTED" and mm.review_advice(report)["automatic_action"] == "NONE"
    assert lifecycle.record("cand-1")["state"] == "MONITORED" and lifecycle.champion(MODEL)["candidate_id"] == "cand-1"

    events = len(lifecycle.events())
    rolled = step(lifecycle, "cand-1", "ROLLED_BACK", actor="human:project-owner", key="rollback-after-drift")
    assert champion_path.read_bytes() == before and rolled["state"] == "ROLLED_BACK"
    again = lifecycle.transition("cand-1", "ROLLED_BACK", expected_version=rolled["version"] - 1, actor="human:project-owner",
                                 reason="fixture", idempotency_key="rollback-after-drift", evidence={})
    assert again == rolled and len(lifecycle.events()) == events + 1 and champion_path.read_bytes() == before
    assert lifecycle.verify_chain() and monitoring.verify_chain()
    assert [event["action"] for event in monitoring.events()] == ["REGISTER_PLAN", "RECORD_SHADOW", "REGISTER_PLAN", "RECORD_SHADOW",
                                                                  "REGISTER_REFERENCE", "RECORD_DRIFT"]
    assert (hashlib.sha256(registry.read_bytes()).hexdigest() if registry.is_file() else None) == registry_before


def test_the_command_line_reports_status_and_verifies_the_log(store, reference, capsys):
    assert mm.main(["status", "--store", str(store.directory)]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["policy"]["enabled"] is False and status["references"] == {MODEL: [1]} and status["chain_intact"] is True
    assert mm.main(["verify-log", "--store", str(store.directory)]) == 0
