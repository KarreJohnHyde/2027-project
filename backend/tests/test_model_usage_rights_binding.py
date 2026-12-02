"""The model usage gate's hash-bound rights path fails closed (synthetic registry entries; no model is loaded)."""
import json

import pytest

from app.services.model_usage_policy import usage_gate

SHA = "b" * 64


@pytest.fixture(autouse=True)
def research_profile(monkeypatch):
    monkeypatch.setenv("MEDTWIN_USAGE_PROFILE", "research")


@pytest.mark.parametrize("resources", [[], "not-a-list", ["not-a-dict"], [{"resource_id": "x"}, 7]])
def test_malformed_rights_bindings_are_refused(resources):
    gate = usage_gate({"model_id": "synthetic", "rights_resources": resources,
                       "artifact_bundle": {"checkpoint_sha256": SHA}})
    assert gate["allowed"] is False and gate["blockers"] == ["RIGHTS_RESOURCE_BINDINGS_INVALID"]


def test_an_unreadable_inventory_and_unbound_weights_both_refuse(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDTWIN_RIGHTS_INVENTORY", str(tmp_path / "missing.json"))
    gate = usage_gate({"model_id": "synthetic", "rights_resources": [{"resource_id": "code", "sha256": "c" * 64}],
                       "artifact_bundle": {"checkpoint_sha256": SHA}})
    assert gate["allowed"] is False
    assert "RIGHTS_INVENTORY_UNAVAILABLE" in gate["blockers"] and "WEIGHTS_RIGHTS_UNVERIFIED" in gate["blockers"]


def test_a_corrupt_inventory_refuses_even_when_the_weights_hash_is_bound(tmp_path, monkeypatch):
    inventory = tmp_path / "resources.json"
    inventory.write_text(json.dumps({"resources": "not-a-list"}), encoding="utf-8")
    monkeypatch.setenv("MEDTWIN_RIGHTS_INVENTORY", str(inventory))
    gate = usage_gate({"model_id": "synthetic", "rights_resources": [{"resource_id": "weights", "sha256": SHA}],
                       "artifact_bundle": {"checkpoint_sha256": SHA}})
    assert gate["allowed"] is False and gate["blockers"] == ["RIGHTS_INVENTORY_UNAVAILABLE"]


def test_an_entry_without_rights_bindings_stays_a_legacy_research_entry():
    gate = usage_gate({"model_id": "synthetic", "artifact_bundle": {"checkpoint_sha256": SHA}})
    assert gate["allowed"] is True and gate["rights_binding_status"] == "LEGACY_RESEARCH_RIGHTS_NOT_BOUND"
    assert "No clinical approval implied" in gate["notice"]
