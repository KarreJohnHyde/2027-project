"""Read-only verification of 3-D anatomy manifest, binary glTF tiers, derivatives, and rights registry."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.tests.private_artifact_guard import require_private_path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = ROOT / "public" / "anatomy" / "manifest.json"
DERIVATIVES_PATH = ROOT / "docs" / "anatomy" / "derivatives.json"
RIGHTS_PATH = ROOT / "rights_registry" / "resources.json"
# Derived GLB binaries are git-ignored and excluded from the public snapshot ("raw/derived anatomy binaries").
DERIVED_BINARIES = ROOT / "public" / "anatomy" / "derived"


def _published_tiers():
    variants = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["variants"]
    return [(variant_id, tier_name, tier["url"]) for variant_id, variant in variants.items()
            for tier_name, tier in (variant.get("tiers") or {}).items() if tier.get("url")]


def test_published_glb_tiers_are_binary_gltf_files():
    require_private_path(DERIVED_BINARIES, directory=True)
    for _, _, url in _published_tiers():
        asset_path = ROOT / "public" / url.lstrip("/")
        assert asset_path.is_file(), f"Missing published GLB tier: {asset_path}"
        assert asset_path.stat().st_size > 0
        with asset_path.open("rb") as handle:
            assert handle.read(4) == b"glTF", f"Invalid binary glTF header in {asset_path}"


def test_anatomy_manifest_derivative_and_licensing_invariants():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["representation_level"] == "L1_GENERIC_REFERENCE"

    systems = manifest["systems"]
    variants = manifest["variants"]
    assert len(systems) == 10
    assert len(variants) == 43
    assert sum(1 for item in variants.values() if item.get("kind") == "STANDALONE_ASSET") == 34
    assert sum(1 for item in variants.values() if item.get("kind") == "ATLAS_REFERENCE") == 9

    for system in systems:
        assert system["default_variant"] in variants
        for variant_id in system["variants"]:
            assert variant_id in variants

    derivatives = json.loads(DERIVATIVES_PATH.read_text(encoding="utf-8"))["variants"]
    tier_url_count = 0
    for variant_id, variant in variants.items():
        lic = variant["license"]
        assert lic.get("id")
        assert lic.get("class")
        assert lic.get("redistribution")
        if lic["class"] == "RESTRICTED":
            assert lic["redistribution"] == "LOCAL_RESEARCH_ONLY_NO_STANDALONE_REDISTRIBUTION"
        if lic["class"] == "NON_COMMERCIAL":
            assert lic["commercial_use"] is False

        for tier_name, tier in (variant.get("tiers") or {}).items():
            url = tier.get("url")
            if not url:
                continue
            tier_url_count += 1
            deriv_tier = derivatives[variant_id]["tiers"][tier_name]
            assert deriv_tier["passed"] is True
            assert deriv_tier["validation"]["errors"] == 0

    assert tier_url_count == 41
    # Failed preview optimization must stay unpublished in manifest.json.
    assert "preview" not in (variants["lungs-transparent-alebogino"].get("tiers") or {})
    assert derivatives["lungs-transparent-alebogino"]["tiers"]["preview"]["passed"] is False


def test_rights_registry_covers_all_anatomy_assets_and_remains_fail_closed():
    rights = json.loads(RIGHTS_PATH.read_text(encoding="utf-8"))
    resources = rights["resources"]
    resource_ids = {row["resource_id"] for row in resources}
    assert len(resources) == len(resource_ids)
    datasets = json.loads((ROOT / "dataset_registry/tasks.json").read_text(encoding="utf-8"))["datasets"]
    models = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"]
    assert {f"{row['id']}:{kind}" for row in datasets for kind in ("dataset", "annotations")} <= resource_ids
    assert {f"{row['model_id']}:weights" for row in models} <= resource_ids

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest_ids = set(manifest["variants"].keys())

    anatomy_entries = [row for row in resources if row.get("resource_type") == "anatomy_asset"]
    assert len(anatomy_entries) == 43
    assert {row["resource_id"] for row in anatomy_entries} == {f"anatomy:{vid}" for vid in manifest_ids}
    assert all(row.get("approval_status") == "REVIEW_REQUIRED" for row in anatomy_entries)


def test_rights_reconciliation_covers_every_npm_lockfile_and_preserves_records():
    from scripts.build_rights_inventory import reconcile_npm

    inventory = json.loads(RIGHTS_PATH.read_bytes())
    by_id = {row["resource_id"]: row for row in inventory["resources"]}
    for lock in (ROOT / "package-lock.json", *sorted(ROOT.glob("tools/*/package-lock.json"))):
        for path, package in json.loads(lock.read_bytes())["packages"].items():
            if "node_modules/" in path and package.get("version"):
                name = path.rsplit("node_modules/", 1)[-1]
                assert f"npm:{name}:{package['version']}" in by_id

    lock = ROOT / "tools/browser-qa/package-lock.json"
    version = json.loads(lock.read_bytes())["packages"]["node_modules/@playwright/test"]["version"]
    package_id = f"npm:@playwright/test:{version}"
    existing = {**inventory, "resources": [row for row in inventory["resources"] if row["resource_id"] != package_id]}
    reconciled = reconcile_npm(ROOT, existing)
    assert reconciled["resources"][:-1] == existing["resources"]
    added = reconciled["resources"][-1]
    assert added["resource_id"] == package_id
    assert added["approval_status"] == "REVIEW_REQUIRED"
    assert added["reviewer"] is added["commercial_use"] is added["redistribution_allowed"] is None
    assert added["rights_evidence"] == [{"path": lock.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(lock.read_bytes()).hexdigest()}]
    assert reconcile_npm(ROOT, reconciled) == reconciled
