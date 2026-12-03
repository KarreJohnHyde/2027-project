"""Coverage must preserve unsupported structures, exact targets, sides and dataset lineage."""
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.routers.universal_structures import router
from app.services import organ_coverage as service
from conftest import get_auth_headers
from tests.private_artifacts import REQUIRE_ENV


@pytest.fixture(scope="module")
def coverage():
    return service.coverage()


def test_reference_and_dataset_are_distinct_from_model_support(coverage):
    rows = {i["label"]: i for i in coverage["items"]}
    assert set(rows) >= {"Hair", "Pineal gland", "Platelets", "Bronchioles", "Gallbladder",
                         "Fallopian tubes", "Cochlea", "Hippocampus", "Fetal head", "Capillaries"}
    assert len(coverage["systems"]) == 25
    assert not any(row["unresolved_links"] for row in rows.values())
    assert not coverage["source_gaps"]
    assert coverage["summary"]["structures"] == len(rows)
    assert coverage["summary"]["without_model"] == sum(not r["models"] for r in rows.values())
    absent = rows["Cornea"]
    assert absent["research_tasks"] and not absent["models"] and not absent["datasets"]
    assert absent["references"] and "NO_REGISTERED_MODEL_TARGET_LINK" in absent["gaps"]
    for side in ("Left", "Right"):
        renal = rows[side + " kidney"]
        assert renal["laterality"] == side.lower()
        assert {r["laterality"] for r in renal["references"]} == {side.lower()}
        assert {m["model_id"] for m in renal["models"]} == {"ct_totalsegmentator_v2"}
        assert all(t.endswith(side.lower()) for t in renal["models"][0]["targets"])
        assert not renal["forecast"]["candidate_endpoints"]
    assert rows["Kidneys"]["forecast"]["status"] == "NOT_VALIDATED"
    assert rows["Kidneys"]["forecast"]["candidate_endpoints"]
    tasks = {t["label"]: t for t in rows["Gallbladder"]["task_coverage"]}
    assert tasks["Gallbladder segmentation"]["state"] == "MODEL_TARGET_LINKED"
    assert tasks["Gallstone and lesion detection"]["state"] == "NO_MODEL_TARGET_LINK"
    heart_assets = [r for r in rows["Heart"]["references"] if r["relation"] == "REFERENCE_ASSET"]
    assert heart_assets
    derived = Path(__file__).resolve().parents[2] / "public" / "anatomy" / "derived"
    if derived.is_dir() or os.environ.get(REQUIRE_ENV) == "1":
        # Private validation never falls back to the public expectation: the derived meshes must be present and linked.
        assert derived.is_dir(), f"Private local artifact not present on this host: {derived} ({REQUIRE_ENV}=1)"
        assert any(r["asset_ids"] for r in heart_assets)
    else:
        # Public checkout: the derived binaries are private, so no geometry may be linked and the gap must say so.
        assert not any(r["asset_ids"] for r in heart_assets)
        assert "NO_LOCAL_DIRECT_REFERENCE_GEOMETRY" in rows["Heart"]["gaps"]


def test_export_links_only_registered_prognosis_systems(coverage):
    forecasts = {row["id"]: row["forecast"] for row in coverage["items"]}
    assert forecasts["organ:urinary:kidneys"]["prognosis_id"] == "kidneys"
    assert forecasts["organ:urinary:left-kidney"]["prognosis_id"] is None
    for forecast in forecasts.values():
        if forecast["prognosis_id"] is None:
            assert forecast["status"] == "NO_ENDPOINT_REGISTERED"
        else:
            capability = service.CAPABILITIES_BY_ID[forecast["prognosis_id"]]
            assert forecast["candidate_endpoints"] == [entry["name"] for entry in capability["outcome_variables"]]
            assert forecast["status"] == capability["model_validation_status"]
    assert service._forecast("unregistered-system")["prognosis_id"] is None


def test_all_source_ids_accounted_for_and_named_outputs_bind(coverage):
    rows = coverage["items"]
    registered = {m["model_id"]: m for m in service.universal_catalogue._registry_models()}
    linked = {m["model_id"] for r in rows for m in r["models"]}
    assert set(coverage["unmapped"]["model_ids"]) == registered.keys() - linked
    tasks, dataset_ids = service._dataset_inventory()
    assert set(coverage["unmapped"]["dataset_task_ids"]) == tasks.keys() - {
        t["task_id"] for r in rows for t in r["datasets"]
    }
    assert set(coverage["unmapped"]["dataset_ids"]) == dataset_ids - {t["dataset_id"] for r in rows for t in r["datasets"]}
    for row in rows:
        for model in row["models"]:
            assert set(model["targets"]) <= set(registered[model["model_id"]]["supported_classes"])
            for task_id in model["matched_dataset_task_ids"]:
                assert model["dataset_version"] and model["dataset_version"] == tasks[task_id]["dataset_version"]
    stone = next(m for r in rows for m in r["models"] if m["model_id"] == "kidney_stone_detector")
    assert stone["matched_dataset_task_ids"] == ["tez-kidney-stone-detection"]


def test_native_ct_class_coverage_preserves_sites_sides_and_composite_outputs(coverage):
    model_id = "ct_totalsegmentator_v2"
    rows = {row["id"]: row for row in coverage["items"]}
    linked = {
        organ_id: set(model["targets"]) for organ_id, row in rows.items()
        for model in row["models"] if model["model_id"] == model_id
    }
    native = next(m for m in service.universal_catalogue._registry_models() if m["model_id"] == model_id)
    labels = set(native["supported_classes"])
    assert set.union(*linked.values()) == labels
    hierarchy = service.universal_structures.registry()["nodes"].values()
    child_nodes = [n for n in hierarchy if n["parent_id"] == "model:" + model_id]
    assert {n["source_id"] for n in child_nodes} == labels
    assert all(n["parent_relation"] == "REGISTERED_TASK_CLASS" for n in child_nodes)

    assert linked["organ:vascular:arteries"] == {
        "brachiocephalic_trunk", "common_carotid_artery_left", "common_carotid_artery_right",
        "iliac_artery_left", "iliac_artery_right", "subclavian_artery_left", "subclavian_artery_right",
    }
    assert linked["organ:vascular:veins"] == {
        "brachiocephalic_vein_left", "brachiocephalic_vein_right", "iliac_vena_left", "iliac_vena_right",
        "inferior_vena_cava", "superior_vena_cava", "pulmonary_vein", "portal_vein_and_splenic_vein",
    }
    assert linked["organ:skeletal:pelvis"] == {"hip_left", "hip_right", "sacrum"}
    assert linked["organ:skeletal:cartilage"] == {"costal_cartilages"}
    assert linked["organ:skeletal:skeleton"] == {"sternum"}
    assert linked["organ:cardiovascular:heart"] == {"heart", "atrial_appendage_left"}
    assert linked["organ:musculoskeletal:muscles"] == {"autochthon_left", "autochthon_right"}
    assert linked["organ:musculoskeletal:muscles"] <= linked["organ:musculoskeletal:skeletal-muscle"]

    for organ_id, linked_task, candidate_task in [
        ("organ:skeletal:cartilage", "Costal cartilage segmentation", "Cartilage degeneration and thickness analysis"),
        ("organ:musculoskeletal:muscles", "Left and right deep back muscle segmentation", "Atrophy and injury analysis"),
    ]:
        row = rows[organ_id]
        states = {t["label"]: t["state"] for t in row["task_coverage"]}
        assert states[linked_task] == "MODEL_TARGET_LINKED"
        assert states[candidate_task] == "NO_MODEL_TARGET_LINK"
        assert {"CT", "MRI"} <= set(row["modalities"])
    assert {"tabular_diabetes_readmission_uci", "tabular_parkinsons_voice_uci"} <= set(coverage["unmapped"]["model_ids"])


def test_missing_data_audit_does_not_remove_organs_or_promote_other_links(monkeypatch, coverage):
    def unavailable():
        raise service.dataset_registry.DatasetTaskAuditUnavailableError("offline")
    monkeypatch.setattr(service, "_dataset_inventory", unavailable)
    result = service.coverage()
    assert result["summary"]["structures"] == coverage["summary"]["structures"]
    assert result["summary"]["with_dataset"] is None
    assert "DATASET_TASK_AUDIT_UNAVAILABLE" in result["source_gaps"]
    organ = next(r for r in result["items"] if r["label"] == "Hippocampus")
    assert "NO_AUDITED_DATASET_TASK_LINK" not in organ["gaps"]
    assert organ["models"] and organ["unresolved_links"] == ["dataset-task:msd-hippocampus-segmentation"]
    assert all(not m["matched_dataset_task_ids"] for m in organ["models"])


def test_missing_models_preserves_dataset_and_atlas_denominators(monkeypatch, coverage):
    def unavailable():
        raise service.RegistryConfigurationError("unavailable")
    monkeypatch.setattr(service.universal_catalogue, "_registry_models", unavailable)
    result = service.coverage()
    assert result["source_gaps"] == ["MODEL_REGISTRY_UNAVAILABLE"]
    for key in ("structures", "with_dataset", "with_reference", "atlas_terms", "atlas_terms_with_profile"):
        assert result["summary"][key] == coverage["summary"][key]
    assert result["summary"]["with_model"] is None and result["summary"]["without_model"] is None
    for organ in result["items"]:
        assert "NO_REGISTERED_MODEL_TARGET_LINK" not in organ["gaps"]
        assert all(t["state"] == "MODEL_REGISTRY_UNAVAILABLE" for t in organ["task_coverage"])


def test_missing_reference_sources_preserves_models(monkeypatch, coverage, tmp_path):
    for key in ("ATLAS", "MANIFEST", "FALLBACK"):
        monkeypatch.setattr(service.universal_structures, key, tmp_path / f"{key}.json")
    result = service.coverage()
    assert result["summary"]["with_model"] == coverage["summary"]["with_model"]
    for key in ("with_reference", "atlas_terms", "atlas_terms_with_profile", "atlas_terms_without_profile"):
        assert result["summary"][key] is None
    assert "REFERENCE_ASSET_MANIFEST_UNAVAILABLE" in result["source_gaps"]
    assert "ATLAS_TERMINOLOGY_UNAVAILABLE" in result["source_gaps"]
    for organ in result["items"]:
        assert "NO_EXACT_REFERENCE_TERM_LINK" not in organ["gaps"]
        assert "NO_LOCAL_DIRECT_REFERENCE_GEOMETRY" not in organ["gaps"]


def test_wrong_target_or_side_keeps_an_explicit_gap():
    entry = {"model_targets": [{"model_id": "kidney", "target": "kidney_left"}]}
    unresolved = []
    assert not service._model_links(entry, {"kidney": {"supported_classes": ["kidney_right"]}}, [], unresolved)
    assert unresolved == ["model:kidney:kidney_left"]
    entry = {"laterality": "left", "anatomy_links": [{"relation": "REFERENCE_ATLAS_TERM", "structure_id": "atlas:right"}]}
    hierarchy = {"nodes": {"atlas:right": {"kind": "atlas_structure", "laterality": "right"}}}
    unresolved = []
    assert not service._reference_links(entry, hierarchy, {}, unresolved)
    assert unresolved == ["atlas:right"]


def test_http_route_requires_account_and_returns_exportable_metadata(test_users, db_session):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as api:
        path = "/api/v1/universal/structures/coverage"
        assert api.get(path).status_code == 401
        response = api.get(path, headers=get_auth_headers(test_users["clinician_a"]))
    assert response.status_code == 200
    assert response.json()["schema_version"] == "medtwin.organ-coverage.v1"
    assert "source_path" not in response.text and "sample_manifest" not in response.text


def test_atlas_term_denominator_includes_unlinked_substructures(coverage):
    nodes = service.universal_structures.registry()["nodes"]
    atlas = {k for k, v in nodes.items() if v["kind"] == "atlas_structure"}
    linked = {r["structure_id"] for i in coverage["items"] for r in i["references"] if r["relation"] == "REFERENCE_ATLAS_TERM"}
    assert coverage["summary"]["atlas_terms"] == len(atlas)
    assert coverage["summary"]["atlas_terms_with_profile"] == len(linked)
    assert set(coverage["unmapped"]["atlas_structure_ids"]) == atlas - linked
    assert service.scope_for_atlas_term(nodes["atlas:visceral.kidney_l"])["profile_ids"] == [
        "organ:urinary:kidneys", "organ:urinary:left-kidney"
    ]
    assert service.scope_for_atlas_term(nodes["atlas:regions.eyelashes_l"])["state"] == "NO_CURATED_PROFILE_LINK"


def test_v11_curated_ancestry_and_registered_side_provenance(coverage):
    by_id = {row["id"]: row for row in coverage["items"]}
    hierarchy = service.universal_structures.registry()
    nodes = hierarchy["nodes"]
    additions = [r for r in by_id.values() if nodes[r["id"]]["source"].startswith("Local ")]
    assert len(additions) >= 195
    refs = [ref for row in additions for ref in row["references"]]
    assert len({ref["structure_id"] for ref in refs}) == len(refs)
    for row in additions:
        assert not row["unresolved_links"]
        if row["parent_id"]:
            assert row["parent_id"] in by_id
            assert row["id"] in hierarchy["children"][row["parent_id"]]
            assert nodes[row["id"]]["parent_relation"] == "CURATED_PROFILE_PARENT"
        for ref in row["references"]:
            node = nodes[ref["structure_id"]]
            assert ref["source_parent_id"] == node["parent_id"]
            assert ref["laterality"] == row["laterality"]
            if row["laterality"]:
                assert ref["laterality_source"] in {"atlas.side", "atlas.name"}
            assert row["id"] in service.scope_for_atlas_term(node)["profile_ids"]
    renal = by_id["organ:urinary:left-renal-pelvis"]
    assert renal["parent_id"] == "organ:urinary:left-kidney"
    assert renal["references"][0]["source_parent_id"] == "atlas:visceral.urinary_system"
    lung = by_id["organ:respiratory:left-upper-lung-lobe"]
    assert lung["parent_id"] == "organ:respiratory:left-lung"
    assert [(r["structure_id"], r["laterality_source"]) for r in lung["references"]] == [
        ("atlas:visceral.superior_lobe_of_left_lung", "atlas.name")]
    assert nodes["atlas:cardiovascular.anterior_basal_segmental_artery_of_left_lung"]["laterality"] is None


def test_substructures_only_use_supported_task_class_and_exact_dataset_version(coverage):
    rows = {r["id"]: r for r in coverage["items"]}
    def targets(key):
        return {(m["model_id"], target) for m in rows[key]["models"] for target in m["targets"]}

    ct = "ct_totalsegmentator_v2"
    for side in ("left", "right"):
        for ordinal, number in (("first", 1), ("eleventh", 11), ("twelfth", 12)):
            assert targets(f"organ:skeletal:{side}-{ordinal}-rib") == {(ct, f"rib_{side}_{number}")}
        for part in ("upper", "lower"):
            assert targets(f"organ:respiratory:{side}-{part}-lung-lobe") == {(ct, f"lung_{part}_lobe_{side}")}
        assert not targets(f"organ:respiratory:{side}-lung")
        for term in ("renal-cortex", "renal-pelvis", "renal-pyramids"):
            row = rows[f"organ:urinary:{side}-{term}"]
            assert row["references"] and not row["models"] and not row["datasets"]
        assert not targets(f"organ:musculoskeletal:{side}-psoas-major")
    assert targets("organ:skeletal:c1-vertebra") == {(ct, "vertebrae_C1")}
    for roman in ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii"):
        row = rows[f"organ:hepatobiliary:liver-segment-{roman}"]
        assert row["parent_id"] == "organ:hepatobiliary:liver"
        assert row["references"] and not row["datasets"] and not row["models"]
    cecum = rows["organ:gastrointestinal:caecum"]
    assert targets(cecum["id"]) == {
        ("gi_kvasir_v2_classifier", "normal-cecum"), ("gi_gastrovision_27class_classifier", "Cecum")}
    for row in (cecum, rows["organ:maternal-fetal:maternal-cervix"]):
        assert not row["references"]
        assert row["forecast"]["status"] == "NO_ENDPOINT_REGISTERED"
        assert all(m["matched_dataset_task_ids"] for m in row["models"])
