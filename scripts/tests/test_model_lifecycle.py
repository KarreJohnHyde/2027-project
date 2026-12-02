"""ml_training/model_lifecycle.py: the governed, disabled-by-default research-model lifecycle (synthetic records only)."""
import json

import pytest

from ml_training import model_lifecycle as lc

SHA = {name: (name * 64)[:64] for name in "abcdef"}
DATA = {"rights_verified": True, "rights_ids": ["fixture-rights"], "phi_training_allowed": False, "uses_user_uploads": False,
        "train_manifest_sha256": SHA["a"], "validation_manifest_sha256": SHA["b"], "test_manifest_sha256": SHA["c"], "patient_disjoint": True}
APPROVAL = {"actor": "human:project-owner", "candidate_id": "cand-1", "model_id": "model_x", "candidate_sha256": SHA["e"],
            "decision": "APPROVE_RESEARCH_PROMOTION"}


@pytest.fixture
def store(tmp_path):
    return lc.LifecycleStore(tmp_path / "lifecycle")


def enable(store):
    store.directory.mkdir(parents=True, exist_ok=True)
    (store.directory / "policy.json").write_text(json.dumps({"enabled": True}), encoding="utf-8")


def step(store, cid, target, evidence=None, key=None, actor="agent:controller"):
    record = store.record(cid)
    return store.transition(cid, target, expected_version=record["version"], actor=actor, reason="fixture",
                            idempotency_key=key or f"{cid}-{target}", evidence=evidence or {})


def to_awaiting_approval(store, cid="cand-1"):
    enable(store)
    store.propose(cid, model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="fixture")
    step(store, cid, "DATA_ELIGIBLE", DATA)
    step(store, cid, "BASELINED", {"predeclared_metrics": ["dice"], "baseline_metrics": {"dice": 0.7}})
    step(store, cid, "CANDIDATE_TRAINING", {"training_approval_id": "fixture-approval", "resource_admission": "ADMIT"})
    step(store, cid, "CANDIDATE_VALIDATED", {"candidate_sha256": SHA["e"], "validation_metrics": {"dice": 0.8}})
    step(store, cid, "FROZEN_EVALUATION_PENDING")
    step(store, cid, "EVALUATED", {"test_metrics": {"dice": 0.79}})
    step(store, cid, "SHADOW_ELIGIBLE", {"predeclared_thresholds_met": True})
    step(store, cid, "SHADOW_EVALUATED", {"shadow_status": "COMPLETED", "shadow_influenced_users": False})
    return step(store, cid, "AWAITING_HUMAN_APPROVAL")


def test_the_policy_is_disabled_by_default_and_never_auto_promotes(store, tmp_path):
    assert store.policy() == lc.DEFAULT_POLICY and lc.DEFAULT_POLICY["enabled"] is False
    store.propose("cand-1", model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="proposal only")
    step(store, "cand-1", "DATA_ELIGIBLE", DATA)
    step(store, "cand-1", "BASELINED", {"predeclared_metrics": ["dice"], "baseline_metrics": {"dice": 0.7}})
    with pytest.raises(lc.LifecycleRefused) as refused:
        step(store, "cand-1", "CANDIDATE_TRAINING", {"training_approval_id": "x", "resource_admission": "ADMIT"})
    assert refused.value.code == "PIPELINE_DISABLED" and store.record("cand-1")["state"] == "BASELINED"
    (store.directory / "policy.json").write_text(json.dumps({"enabled": True, "auto_promote": True}), encoding="utf-8")
    with pytest.raises(lc.LifecycleRefused, match="POLICY_AUTO_PROMOTE_NOT_PERMITTED"):
        store.policy()


def test_the_store_may_not_live_in_the_serving_registry():
    with pytest.raises(lc.LifecycleRefused, match="STORE_INSIDE_SERVING_REGISTRY"):
        lc.LifecycleStore(lc.SERVING_REGISTRY_DIR / "lifecycle")


@pytest.mark.parametrize("change, code", [
    ({"rights_verified": False}, "RIGHTS_NOT_VERIFIED"),
    ({"phi_training_allowed": True}, "PHI_OR_UPLOAD_TRAINING_NOT_PERMITTED"),
    ({"uses_user_uploads": True}, "PHI_OR_UPLOAD_TRAINING_NOT_PERMITTED"),
    ({"test_manifest_sha256": "missing"}, "SPLIT_MANIFEST_HASHES_REQUIRED"),
    ({"patient_disjoint": False}, "PATIENT_DISJOINT_SPLIT_REQUIRED"),
])
def test_data_eligibility_requires_rights_no_phi_and_frozen_patient_disjoint_splits(store, change, code):
    store.propose("cand-1", model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="fixture")
    with pytest.raises(lc.LifecycleRefused) as refused:
        step(store, "cand-1", "DATA_ELIGIBLE", {**DATA, **change})
    assert refused.value.code == code and store.record("cand-1")["version"] == 1


def test_impossible_transitions_and_stale_versions_are_refused_and_change_nothing(store):
    store.propose("cand-1", model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="fixture")
    with pytest.raises(lc.LifecycleRefused, match="TRANSITION_NOT_ALLOWED"):
        step(store, "cand-1", "RESEARCH_PROMOTED", {"approval": APPROVAL})
    with pytest.raises(lc.LifecycleRefused, match="STALE_VERSION"):
        store.transition("cand-1", "DATA_ELIGIBLE", expected_version=7, actor="agent:controller", reason="race", idempotency_key="k", evidence=DATA)
    assert store.record("cand-1")["state"] == "REGISTERED" and len(store.events()) == 1


def test_a_repeated_request_is_idempotent_and_a_reused_key_with_another_request_is_refused(store):
    store.propose("cand-1", model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="fixture")
    first = step(store, "cand-1", "DATA_ELIGIBLE", DATA, key="same")
    again = store.transition("cand-1", "DATA_ELIGIBLE", expected_version=1, actor="agent:controller", reason="retry", idempotency_key="same", evidence=DATA)
    assert again == first and len(store.events()) == 2
    with pytest.raises(lc.LifecycleRefused, match="IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_REQUEST"):
        store.transition("cand-1", "DATA_BLOCKED", expected_version=2, actor="agent:controller", reason="x", idempotency_key="same")


def test_training_needs_approval_and_admission_even_when_enabled(store):
    enable(store)
    store.propose("cand-1", model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="fixture")
    step(store, "cand-1", "DATA_ELIGIBLE", DATA)
    step(store, "cand-1", "BASELINED", {"predeclared_metrics": ["dice"], "baseline_metrics": {"dice": 0.7}})
    with pytest.raises(lc.LifecycleRefused, match="TRAINING_APPROVAL_REQUIRED"):
        step(store, "cand-1", "CANDIDATE_TRAINING", {"resource_admission": "ADMIT"})
    with pytest.raises(lc.LifecycleRefused, match="RESOURCE_ADMISSION_REQUIRED"):
        step(store, "cand-1", "CANDIDATE_TRAINING", {"training_approval_id": "a", "resource_admission": "DEFER_LOW_RAM"}, key="k2")


def test_the_frozen_test_is_used_once_and_a_missed_threshold_cannot_reach_shadow(store):
    enable(store)
    store.propose("cand-1", model_id="model_x", base_checkpoint_sha256=SHA["d"], actor="agent:controller", reason="fixture")
    for target, evidence in (("DATA_ELIGIBLE", DATA), ("BASELINED", {"predeclared_metrics": ["dice"], "baseline_metrics": {"dice": 0.7}}),
                             ("CANDIDATE_TRAINING", {"training_approval_id": "a", "resource_admission": "ADMIT"}),
                             ("CANDIDATE_VALIDATED", {"candidate_sha256": SHA["e"], "validation_metrics": {"dice": 0.8}}),
                             ("FROZEN_EVALUATION_PENDING", {}), ("EVALUATED", {"test_metrics": {"dice": 0.5}})):
        step(store, "cand-1", target, evidence)
    assert store.record("cand-1")["frozen_test_used"] is True
    with pytest.raises(lc.LifecycleRefused, match="PREDECLARED_THRESHOLDS_NOT_MET"):
        step(store, "cand-1", "SHADOW_ELIGIBLE", {"predeclared_thresholds_met": False})
    assert step(store, "cand-1", "TEST_FAILED")["state"] == "TEST_FAILED"
    record = store.record("cand-1")
    record_path = store.directory / "candidates" / "cand-1.json"
    record.update(state="FROZEN_EVALUATION_PENDING")  # even a hand-edited state cannot reopen the frozen test
    record_path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(lc.LifecycleRefused, match="FROZEN_TEST_ALREADY_USED"):
        step(store, "cand-1", "EVALUATED", {"test_metrics": {"dice": 0.9}}, key="second-look")


@pytest.mark.parametrize("approval, code", [
    (None, "HUMAN_APPROVAL_REQUIRED"),
    ({**APPROVAL, "actor": "agent:controller"}, "APPROVAL_MUST_COME_FROM_A_HUMAN"),
    ({**APPROVAL, "candidate_sha256": SHA["f"]}, "APPROVAL_DOES_NOT_MATCH_THIS_CANDIDATE"),
    ({**APPROVAL, "model_id": "other_model"}, "APPROVAL_DOES_NOT_MATCH_THIS_CANDIDATE"),
    ({**APPROVAL, "decision": "MAYBE"}, "APPROVAL_DOES_NOT_MATCH_THIS_CANDIDATE"),
])
def test_promotion_is_refused_without_an_exact_human_approval(store, approval, code):
    to_awaiting_approval(store)
    with pytest.raises(lc.LifecycleRefused) as refused:
        step(store, "cand-1", "RESEARCH_PROMOTED", {"approval": approval} if approval else {})
    assert refused.value.code == code
    assert store.champion("model_x") is None and store.record("cand-1")["state"] == "AWAITING_HUMAN_APPROVAL"


def test_promotion_moves_only_the_research_pointer_and_rollback_restores_the_previous_champion(store):
    to_awaiting_approval(store, "cand-0")
    step(store, "cand-0", "RESEARCH_PROMOTED", {"approval": {**APPROVAL, "candidate_id": "cand-0"}})
    first = store.champion("model_x")
    assert first["candidate_id"] == "cand-0" and first["serving_registry_changed"] is False and first["previous"] is None
    to_awaiting_approval(store, "cand-1")
    promoted = step(store, "cand-1", "RESEARCH_PROMOTED", {"approval": APPROVAL})
    assert promoted["champion_pointer_changed"] is True and store.champion("model_x")["previous"]["candidate_id"] == "cand-0"
    step(store, "cand-1", "ROLLED_BACK")
    assert store.champion("model_x")["candidate_id"] == "cand-0"
    assert store.verify_chain()


def test_a_failed_record_write_puts_the_champion_pointer_back(store, monkeypatch):
    to_awaiting_approval(store)
    real = lc._atomic_write

    def failing(path, value):
        if path.parent.name == "candidates" and value.get("state") == "RESEARCH_PROMOTED":
            raise OSError("disk full (injected)")
        return real(path, value)

    monkeypatch.setattr(lc, "_atomic_write", failing)
    with pytest.raises(OSError, match="injected"):
        step(store, "cand-1", "RESEARCH_PROMOTED", {"approval": APPROVAL})
    assert store.champion("model_x") is None and store.record("cand-1")["state"] == "AWAITING_HUMAN_APPROVAL"


def test_the_event_log_is_hash_chained_and_tampering_is_detected(store):
    to_awaiting_approval(store)
    assert store.verify_chain() and [event["sequence"] for event in store.events()] == list(range(1, 11))
    path = store.directory / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    edited = json.loads(lines[3])
    edited["actor"] = "human:someone-else"
    lines[3] = json.dumps(edited, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert store.verify_chain() is False
