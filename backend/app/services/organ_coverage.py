"""Resolve curated organ scope against current registries without running medical models."""
from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath, PureWindowsPath
import re

from app.services import dataset_registry, universal_catalogue, universal_structures
from app.services.model_registry import RegistryConfigurationError
from app.services.prognosis_registry import CAPABILITIES_BY_ID


def _dataset_inventory():
    audit = dataset_registry.load_dataset_task_audit()
    tasks = {}
    for dataset in audit["datasets"]:
        for task in dataset["tasks"]:
            task_id = task["task_id"]
            if task_id in tasks:
                raise dataset_registry.DatasetTaskAuditUnavailableError("Ambiguous dataset task identifier")
            tasks[task_id] = {
                "task_id": task_id,
                "dataset_id": dataset["id"],
                "title": dataset.get("title") or dataset["id"],
                "modality": dataset.get("modality"),
                "target": task.get("target"),
                "training_eligible": task["training_eligible"],
                "readiness": task.get("readiness"),
                "license_status": (dataset.get("license") or {}).get("status"),
                "license_scope": (dataset.get("license") or {}).get("authorization_scope"),
                "dataset_version": (task.get("preparation") or {}).get("dataset_version"),
            }
    return tasks, {dataset["id"] for dataset in audit["datasets"]}


def _relative_report(value):
    if not isinstance(value, str) or not value:
        return None
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or PureWindowsPath(value).drive or ".." in path.parts:
        return None
    return path.as_posix()


def _model_links(entry, registry, tasks, unresolved):
    linked = defaultdict(list)
    for link in entry["model_targets"]:
        model_id, target = link["model_id"], link["target"]
        model = registry.get(model_id)
        if model is None or target not in model.get("supported_classes", []):
            unresolved.append(f"model:{model_id}:{target}")
        elif target not in linked[model_id]:
            linked[model_id].append(target)
    models = []
    for model_id, targets in linked.items():
        model = registry[model_id]
        bundle = model.get("artifact_bundle") or {}
        version = bundle.get("dataset_version")
        models.append({
            "model_id": model_id,
            "label": model.get("display_name") or model_id,
            "task": model["task"],
            "targets": targets,
            "modalities": model.get("supported_modalities", []),
            "status": model["status"],
            "output_schema": {"task": model["task"], "classes": model.get("supported_classes", [])},
            "checkpoint_sha256": bundle.get("checkpoint_sha256"),
            "dataset_version": version,
            "preprocessing_version": bundle.get("preprocessing_version"),
            "evaluation_report": _relative_report(bundle.get("evaluation_report_path")),
            "matched_dataset_task_ids": [
                t["task_id"] for t in tasks
                if isinstance(version, str) and re.fullmatch(r"[a-fA-F0-9]{64}", version) and t["dataset_version"] == version
            ],
        })
    return models


def _reference_links(entry, hierarchy, available, unresolved):
    result = []
    for link in entry["anatomy_links"]:
        relation = link["relation"]
        if relation == "REFERENCE_ATLAS_TERM":
            identifier = "atlas:" + link["structure_id"].removeprefix("atlas:")
            kind = "atlas_structure"
        elif relation == "REFERENCE_ASSET":
            identifier = "asset:" + link["structure_id"].removeprefix("asset:")
            kind = "asset"
        else:
            continue
        node = hierarchy["nodes"].get(identifier)
        if not node or node["kind"] != kind or (
            entry.get("laterality") and entry["laterality"] != node["laterality"]
        ):
            unresolved.append(identifier)
            continue
        local_assets = []
        for asset_id in node["asset_ids"]:
            if asset_id not in available:
                asset = hierarchy["assets"].get(asset_id)
                available[asset_id] = bool(asset and universal_structures.asset_status(asset)["local_available"])
            if available[asset_id]:
                local_assets.append(asset_id)
        result.append({"structure_id": node["id"], "label": node["label"], "relation": relation,
                       "source_parent_id": node["parent_id"], "laterality": node["laterality"],
                       "laterality_source": node["laterality_source"], "asset_ids": local_assets})
    return result


def _forecast(prognosis_id):
    profile = CAPABILITIES_BY_ID.get(prognosis_id)
    if not profile:
        return {"prognosis_id": None, "status": "NO_ENDPOINT_REGISTERED", "candidate_endpoints": [], "horizon": None}
    return {
        "prognosis_id": profile["organ_system"],
        "status": profile["model_validation_status"],
        "candidate_endpoints": [v["name"] for v in profile["outcome_variables"]],
        "horizon": profile["forecast_horizon"],
    }


def _atlas_profiles(entries, nodes):
    profiles = defaultdict(list)
    for entry in entries:
        if entry["kind"] != "organ":
            continue
        for link in entry["anatomy_links"]:
            if link["relation"] != "REFERENCE_ATLAS_TERM":
                continue
            identifier = "atlas:" + link["structure_id"].removeprefix("atlas:")
            node = nodes.get(identifier)
            if node and (not entry.get("laterality") or entry["laterality"] == node["laterality"]):
                profiles[identifier].append(entry["id"])
    return profiles


def scope_for_atlas_term(node):
    profiles = _atlas_profiles(universal_catalogue.bundle()["entries"], {node["id"]: node})[node["id"]]
    return {"state": "CURATED_PROFILE_LINKED" if profiles else "NO_CURATED_PROFILE_LINK",
            "profile_ids": profiles}


def coverage():
    base = universal_catalogue.bundle()
    source_gaps = []
    try:
        models = {model["model_id"]: model for model in universal_catalogue._registry_models()}
    except RegistryConfigurationError:
        models = {}
        source_gaps.append("MODEL_REGISTRY_UNAVAILABLE")
    try:
        hierarchy = universal_structures.registry(base=base, models=list(models.values()))
    except (OSError, ValueError, KeyError, TypeError):
        hierarchy = {"nodes": {}, "assets": {}}
        source_gaps.append("STRUCTURE_HIERARCHY_UNAVAILABLE")
    else:
        if not hierarchy["sources"]["atlas_terms_available"]:
            source_gaps.append("ATLAS_TERMINOLOGY_UNAVAILABLE")
        if not hierarchy["sources"]["manifest_available"]:
            source_gaps.append("REFERENCE_ASSET_MANIFEST_UNAVAILABLE")
        if not hierarchy["sources"]["atlas_geometry_index_available"]:
            source_gaps.append("ATLAS_GEOMETRY_INDEX_UNAVAILABLE")
    try:
        tasks, dataset_ids = _dataset_inventory()
    except dataset_registry.DatasetTaskAuditUnavailableError:
        tasks, dataset_ids = {}, set()
        source_gaps.append("DATASET_TASK_AUDIT_UNAVAILABLE")

    models_known = "MODEL_REGISTRY_UNAVAILABLE" not in source_gaps
    datasets_known = "DATASET_TASK_AUDIT_UNAVAILABLE" not in source_gaps
    atlas_known = bool(hierarchy.get("sources", {}).get("atlas_terms_available"))
    references_known = atlas_known and hierarchy["sources"]["manifest_available"]
    geometry_known = references_known and hierarchy["sources"]["atlas_geometry_index_available"]
    items, used_models, used_tasks = [], set(), set()
    asset_availability = {}
    for entry in base["entries"]:
        if entry["kind"] != "organ":
            continue
        scope = entry.get("research_scope") or {}
        declared_tasks = scope.get("dataset_task_ids", [])
        datasets = [tasks[tid] for tid in declared_tasks if tid in tasks]
        unresolved = [f"dataset-task:{tid}" for tid in declared_tasks if tid not in tasks]
        linked = _model_links(entry, models, datasets, unresolved)
        linked_ids = {model["model_id"] for model in linked}
        unresolved_models = {ref.split(":", 2)[1] for ref in unresolved if ref.startswith("model:")}
        task_coverage = []
        for label in scope.get("research_tasks", []):
            declared = scope.get("task_model_ids", {}).get(label, [])
            model_ids = [mid for mid in declared if mid in linked_ids]
            state = "MODEL_TARGET_LINKED" if model_ids else "NO_MODEL_TARGET_LINK"
            if not models_known:
                state = "MODEL_REGISTRY_UNAVAILABLE"
            elif set(declared) - linked_ids or set(declared) & unresolved_models:
                state = "SOURCE_LINK_UNRESOLVED"
            task_coverage.append({"label": label, "model_ids": model_ids, "state": state})
        references = _reference_links(entry, hierarchy, asset_availability, unresolved)
        forecast = _forecast(scope.get("prognosis_id"))
        used_models.update(m["model_id"] for m in linked)
        used_tasks.update(t["task_id"] for t in datasets)

        gaps = list(source_gaps)
        if not scope.get("research_tasks"):
            gaps.append("RESEARCH_TASK_SCOPE_UNSPECIFIED")
        if not scope.get("modalities"):
            gaps.append("RESEARCH_MODALITIES_UNSPECIFIED")
        if models_known and not linked:
            gaps.append("NO_REGISTERED_MODEL_TARGET_LINK")
        if linked and any(row["state"] != "MODEL_TARGET_LINKED" for row in task_coverage):
            gaps.append("RESEARCH_TASKS_WITHOUT_MODEL_TARGET_LINK")
        if datasets_known and not datasets:
            gaps.append("NO_AUDITED_DATASET_TASK_LINK")
        if datasets_known and any(not m["matched_dataset_task_ids"] for m in linked):
            gaps.append("MODEL_DATASET_VERSION_LINK_UNVERIFIED")
        if references_known and not references:
            gaps.append("NO_EXACT_REFERENCE_TERM_LINK")
        elif geometry_known and references and not any(ref["asset_ids"] for ref in references):
            gaps.append("NO_LOCAL_DIRECT_REFERENCE_GEOMETRY")
        if forecast["status"] != "VALIDATED":
            gaps.append("FORECAST_ENDPOINT_UNAVAILABLE")
        if unresolved:
            gaps.append("UNRESOLVED_SOURCE_LINK")
        items.append({
            "id": entry["id"], "label": entry["label"], "system_ids": entry["system_ids"], "parent_id": entry.get("parent_id"),
            "synonyms": entry["synonyms"], "laterality": entry.get("laterality"),
            "modalities": scope.get("modalities", []),
            "research_tasks": scope.get("research_tasks", []), "task_coverage": task_coverage,
            "models": linked, "datasets": datasets, "references": references, "forecast": forecast,
            "unresolved_links": unresolved, "gaps": gaps,
        })

    with_model = sum(bool(i["models"]) for i in items)
    atlas_ids = {key for key, node in hierarchy["nodes"].items() if node["kind"] == "atlas_structure"}
    scoped_atlas = {r["structure_id"] for item in items for r in item["references"] if r["relation"] == "REFERENCE_ATLAS_TERM"}
    return {
        "schema_version": "medtwin.organ-coverage.v1",
        "catalogue_version": base["version"],
        "systems": [{"id": s["id"], "label": s["label"]} for s in base["systems"]],
        "summary": {
            "structures": len(items),
            "with_model": with_model if models_known else None,
            "without_model": len(items) - with_model if models_known else None,
            "with_dataset": sum(bool(i["datasets"]) for i in items) if datasets_known else None,
            "with_reference": sum(bool(i["references"]) for i in items) if references_known else None,
            "atlas_terms": len(atlas_ids) if atlas_known else None,
            "atlas_terms_with_profile": len(scoped_atlas) if atlas_known else None,
            "atlas_terms_without_profile": len(atlas_ids - scoped_atlas) if atlas_known else None,
        },
        "unmapped": {
            "model_ids": sorted(models.keys() - used_models),
            "dataset_task_ids": sorted(tasks.keys() - used_tasks),
            "dataset_ids": sorted(dataset_ids - {tasks[tid]["dataset_id"] for tid in used_tasks}),
            "atlas_structure_ids": sorted(atlas_ids - scoped_atlas),
        },
        "source_gaps": source_gaps,
        "notice": (
            "Research tasks and modalities describe the requested scope. Model links identify registered output "
            "targets. Dataset links identify relevant audited tasks. Matching version identifiers are reported "
            "separately. Reference assets are checked for local presence and declared size. "
            "Each run still requires its model, rights and input checks."
        ),
        "items": items,
    }
