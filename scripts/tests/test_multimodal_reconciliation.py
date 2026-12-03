"""Dependency reconciliation in scripts/verify_multimodal_stack.py (2026-11-15 remediation).

The 2026-11-15 run crashed with PackageNotFoundError on a package from the 2026-11-07 inventory that is no longer
installed. These tests use a synthetic inventory and a synthetic installed set (no packages are installed or removed).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from scripts.tests.private_artifact_guard import require_private_path

sys.path.insert(0, str(Path(__file__).parents[1]))
import verify_multimodal_stack as stack  # noqa: E402


def dist(name, version, requires=()):
    return {"name": name, "version": version, "requires": list(requires)}


@pytest.fixture
def environment(tmp_path, monkeypatch):
    inventory = tmp_path / "installed-before.txt"
    inventory.write_text("same==1.0\nbumped==1.0\ngone-optional==1.0\ngone-required==1.0\n", encoding="utf-8")
    installed = {stack.normalize(d["name"]): d for d in (
        dist("same", "1.0"), dist("bumped", "2.0"), dist("newcomer", "0.1"),
        dist("core-root", "3.0", ["gone-required>=1"]), dist("capability-root", "1.0", ["bumped"]))}
    monkeypatch.setattr(stack, "HISTORICAL_INVENTORY", inventory)
    monkeypatch.setattr(stack, "current_version", lambda name: (installed.get(stack.normalize(name)) or {}).get("version"))
    declared = {"core_runtime": [{"name": "core-root", "declared": "==3.0", "extras": [], "installed": "3.0", "status": "SATISFIED"}],
                "multimodal_stack": [], "third_party_research": [], "torch_variant": []}
    closures = {"demo_capability": stack.closure([("capability-root", set())], installed)}
    return installed, declared, closures


def by_name(result):
    return {entry["name"]: entry for entry in result["entries"]}


def test_unchanged_changed_removed_and_added_are_all_reported(environment):
    installed, declared, closures = environment
    result = stack.reconcile(installed, declared, closures)
    entries = by_name(result)
    assert result["historical_entries"] == 4 and set(entries) == {"same", "bumped", "gone-optional", "gone-required"}
    assert entries["same"]["status"] == "UNCHANGED" and entries["same"]["disposition"] == "UNCHANGED"
    assert entries["bumped"] == {**entries["bumped"], "status": "VERSION_CHANGED", "historical_version": "1.0", "current_version": "2.0"}
    assert entries["bumped"]["affects_executed_capabilities"] == ["demo_capability"]
    assert entries["gone-optional"]["status"] == "REMOVED" and entries["gone-optional"]["current_version"] is None
    assert entries["gone-optional"]["disposition"] == "HISTORICAL_DRIFT_OPTIONAL_ABSENT"
    assert [row["name"] for row in result["added_since_historical_inventory"]] == ["capability-root", "core-root", "newcomer"]
    assert result["counts"] == {"UNCHANGED": 1, "VERSION_CHANGED": 1, "REMOVED": 2, "ADDED_SINCE": 3}


def test_a_removed_package_still_required_by_the_declared_runtime_fails(environment):
    installed, declared, closures = environment
    result = stack.reconcile(installed, declared, closures)
    entry = by_name(result)["gone-required"]
    assert entry["disposition"] == "MISSING_REQUIRED_DEPENDENCY" and entry["strictly_required"] is True
    capabilities = {"demo_capability": {"status": "PASS"}}
    status, _, _, missing = stack.overall_status(capabilities, declared, result)
    assert status == "FAILED" and [m["name"] for m in missing] == ["gone-required"]


def test_optional_drift_alone_does_not_fail_a_valid_current_runtime(environment, tmp_path, monkeypatch):
    installed, declared, closures = environment
    inventory = tmp_path / "optional-only.txt"
    inventory.write_text("same==1.0\nbumped==1.0\ngone-optional==1.0\n", encoding="utf-8")
    monkeypatch.setattr(stack, "HISTORICAL_INVENTORY", inventory)
    result = stack.reconcile(installed, declared, closures)
    status, failed, strict, missing = stack.overall_status({"demo_capability": {"status": "PASS"}}, declared, result)
    assert status == "PASSED_WITH_HISTORICAL_DRIFT" and not failed and not strict and not missing


def test_a_failed_capability_or_unsatisfied_strict_declaration_fails(environment):
    installed, declared, closures = environment
    result = stack.reconcile(installed, {**declared}, closures)
    result["entries"] = [entry for entry in result["entries"] if entry["name"] != "gone-required"]
    assert stack.overall_status({"demo_capability": {"status": "FAIL"}}, declared, result)[0] == "FAILED"
    mismatch = {**declared, "multimodal_stack": [{"name": "kornia", "declared": "==0.9.0", "installed": "0.8.0", "status": "VERSION_MISMATCH"}]}
    assert stack.overall_status({"demo_capability": {"status": "PASS"}}, mismatch, result)[0] == "FAILED"


def test_a_capability_whose_root_is_not_installed_fails_without_importing(monkeypatch):
    called = []
    monkeypatch.setattr(stack, "CHECKS", {"kornia_identity_warp": lambda state: called.append(1)})
    results = stack.run_capabilities("cpu", False, installed={})
    assert results["kornia_identity_warp"]["status"] == "FAIL" and results["kornia_identity_warp"]["reason"] == "MISSING_REQUIRED_DEPENDENCY"
    assert not called


def test_a_raising_capability_is_reported_and_does_not_stop_the_others(monkeypatch):
    def boom(state):
        raise AttributeError("synthetic incompatibility")
    monkeypatch.setattr(stack, "CHECKS", {"kornia_identity_warp": boom, "dicom_pixel_to_3d_reference": lambda state: "PASS"})
    installed = {stack.normalize(name): dist(name, "1") for name in ("kornia", "torch", "highdicom", "numpy")}
    results = stack.run_capabilities("cpu", False, installed)
    assert results["kornia_identity_warp"]["reason"] == "FUNCTIONAL_ERROR" and "synthetic incompatibility" in results["kornia_identity_warp"]["error"]
    assert results["dicom_pixel_to_3d_reference"] == {"status": "PASS", "detail": "PASS"}


def _biomedclip_failure(message):
    def check(state):
        raise AttributeError(message)
    return check


def _versions(monkeypatch, transformers, open_clip):
    monkeypatch.setattr(stack, "current_version", lambda name: {"transformers": transformers, "open-clip-torch": open_clip}.get(name))


BIOMEDCLIP_ROOTS = {stack.normalize(name): dist(name, "1") for name in ("open-clip-torch", "transformers", "torch", "pillow")}


def test_the_declared_biomedclip_incompatibility_is_unavailable_not_failed(monkeypatch, environment):
    monkeypatch.setattr(stack, "CHECKS", {"biomedclip_encoders": _biomedclip_failure("BertTokenizer has no attribute batch_encode_plus")})
    _versions(monkeypatch, "5.22.2", "3.2.0")
    results = stack.run_capabilities("cpu", False, BIOMEDCLIP_ROOTS)
    assert results["biomedclip_encoders"]["status"] == "UNAVAILABLE"
    assert results["biomedclip_encoders"]["reason"] == "KNOWN_INCOMPATIBILITY_DECLARED_UNAVAILABLE"
    installed, declared, closures = environment
    reconciliation = {"entries": []}
    assert stack.overall_status(results, declared, reconciliation)[0] == "PASSED_WITH_UNAVAILABLE_CAPABILITY"


def test_the_same_error_under_other_versions_still_fails(monkeypatch):
    monkeypatch.setattr(stack, "CHECKS", {"biomedclip_encoders": _biomedclip_failure("BertTokenizer has no attribute batch_encode_plus")})
    _versions(monkeypatch, "4.57.6", "3.2.0")
    assert stack.run_capabilities("cpu", False, BIOMEDCLIP_ROOTS)["biomedclip_encoders"]["status"] == "FAIL"
    _versions(monkeypatch, "5.22.2", "3.3.0")
    assert stack.run_capabilities("cpu", False, BIOMEDCLIP_ROOTS)["biomedclip_encoders"]["status"] == "FAIL"


def test_a_different_biomedclip_error_still_fails(monkeypatch, environment):
    monkeypatch.setattr(stack, "CHECKS", {"biomedclip_encoders": _biomedclip_failure("checkpoint shape mismatch")})
    _versions(monkeypatch, "5.22.2", "3.2.0")
    results = stack.run_capabilities("cpu", False, BIOMEDCLIP_ROOTS)
    assert results["biomedclip_encoders"]["status"] == "FAIL"
    installed, declared, closures = environment
    assert stack.overall_status(results, declared, {"entries": []})[0] == "FAILED"


def test_the_historical_result_is_never_overwritten():
    with pytest.raises(SystemExit):
        stack.main(["--output", str(stack.HISTORICAL_RESULT)])


def test_the_real_historical_inventory_has_182_entries_and_reconciles_without_raising():
    require_private_path(stack.HISTORICAL_INVENTORY)  # artifacts/ stays out of the public repository
    installed = stack.installed_distributions()
    declared = stack.declared_requirements(installed)
    result = stack.reconcile(installed, declared, {})
    assert result["historical_entries"] == 182
    assert sum(result["counts"][key] for key in ("UNCHANGED", "VERSION_CHANGED", "REMOVED")) == 182
