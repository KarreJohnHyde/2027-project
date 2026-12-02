"""Case-specific citations for a curated structure, without anatomical inference."""
from __future__ import annotations

from math import isfinite
import re

from app.services import universal_catalogue, universal_structures
from app.services.model_registry import RegistryConfigurationError


NATIVE_LIMIT = 256
SHA256 = re.compile(r"[a-f0-9]{64}", re.I)
OUTPUT_TASKS = {
    "classification": {"image_classification"},
    "multilabel_classification": {"multilabel_image_classification"},
    "chest_radiograph_findings": {"multilabel_image_classification"},
    "volume_segmentation": {"volumetric_semantic_segmentation"},
    "segmentation": {"semantic_segmentation"},
    "detection": {"object_detection"},
}


class UnknownOrganError(LookupError):
    pass


def _probability(value):
    return type(value) in (int, float) and 0 <= value <= 1 and isfinite(value)


def native_output_labels(output, comparable):
    """Project actual selected classes or non-empty outputs, never a model's entire vocabulary."""
    kind = output.get("type")
    if not isinstance(kind, str):
        return [], False
    labels = []
    truncated = False
    if kind == "classification" and _probability(output.get("top_probability")):
        labels = [output.get("top_class")]
    elif kind == "chest_radiograph_findings":
        labels = [c["label"] for c in comparable if c["positive"]]
    elif kind in {"volume_segmentation", "segmentation", "multilabel_classification", "detection"}:
        key = {"volume_segmentation": "structures", "segmentation": "segments",
               "multilabel_classification": "labels", "detection": "boxes"}[kind]
        records = output.get(key)
        if not isinstance(records, list):
            return [], False
        truncated = len(records) > NATIVE_LIMIT
        for row in records[:NATIVE_LIMIT]:
            if not isinstance(row, dict):
                continue
            if kind == "multilabel_classification":
                score, threshold = row.get("probability"), row.get("threshold")
                if row.get("at_or_above_threshold") is True and _probability(score) and _probability(threshold) and score >= threshold:
                    labels.append(row.get("label"))
            elif kind == "detection":
                score, threshold = row.get("score"), output.get("display_score_threshold")
                if row.get("above_display_threshold") is True and _probability(score) and _probability(threshold) and score >= threshold:
                    labels.append(output.get("class"))
            else:
                count = row.get("voxels" if kind == "volume_segmentation" else "area_px")
                if type(count) is int and count > 0:
                    labels.append(row.get("structure" if kind == "volume_segmentation" else "segment"))
    return list(dict.fromkeys(s for s in labels if isinstance(s, str) and 0 < len(s) <= 128)), truncated


def _mention_pattern(entry, hierarchy):
    names = {entry["label"], *entry["synonyms"]}
    for ref in entry["anatomy_links"]:
        if ref["relation"] == "REFERENCE_ATLAS_TERM":
            node = hierarchy.get("atlas:" + ref["structure_id"].removeprefix("atlas:"))
            if node and (not entry.get("laterality") or node["laterality"] == entry["laterality"]):
                names.add(node["label"])
    words = "|".join(re.escape(s) for s in sorted(names, key=lambda s: (-len(s), s)) if s)
    return re.compile(r"(?<!\w)(?:(?P<before>left|right|bilateral)\s+)?(?P<organ>" + words
                      + r")(?!\w)(?:\s*\((?P<after>left|right|bilateral)\))?", re.I)


def _citation(node, finding, source):
    return {
        "node_id": node["id"], "finding_id": finding["finding_id"], "source_file_id": source["source_file_id"],
        "source_sha256": source["details"]["sha256"], "examination_id": node["examination_id"],
        "review_status": node["review_status"], "timestamp": node["timestamp"],
        "source_page": None, "source_start": None, "source_end": None, "source_span": None, "excerpt": None,
        "model_id": None, "checkpoint_sha256": None, "assertion": None, "laterality": None,
    }


def _mentions(node, entry, pattern, citation):
    detail = node["details"]
    text, start, end = node["source_span"], node["source_start"], node["source_end"]
    if (not text or type(start) is not int or type(end) is not int or start < 0 or end - start < len(text)
            or (end - start != len(text) and len(text) != 256)
            or detail.get("duplicate_of") or detail.get("correction_state") in {
                "CORRECTION_PROPOSED", "CORRECTION_APPLIED_TO_EFFECTIVE_VIEW", "REMOVED_IN_EFFECTIVE_VIEW"}):
        return
    side = entry.get("laterality")
    recorded = (detail.get("laterality") or "").lower()
    if side and recorded and side != recorded:
        return
    for match in pattern.finditer(text):
        literal = (match["before"] or match["after"] or "").lower()
        if not literal:
            initial = re.match(r"^(left|right|bilateral)\b", match["organ"], re.I)
            literal = initial[1].lower() if initial else ""
        if side and not literal:
            # A complete curated name can contain its side, e.g. "superior lobe of left lung".
            mentioned_sides = {word.lower() for word in re.findall(r"\b(left|right|bilateral)\b", match["organ"], re.I)}
            if mentioned_sides == {side}:
                literal = side
        if (side and literal != side) or (literal and recorded and literal != recorded):
            continue
        if side and not recorded and re.search(r"\b" + ("right" if side == "left" else "left") + r"\b", text, re.I):
            continue
        yield {**citation, "kind": "SOURCE_MENTION", "label": node["label"],
               "assertion": node.get("assertion"), "temporality": detail.get("temporality"),
               "certainty": detail.get("certainty"), "laterality": literal or None,
               "source_page": node.get("source_page"), "source_start": start + match.start(),
               "source_end": start + match.end(), "source_span": match.group(), "excerpt": text}


def lookup(case, db, organ_id, limit):
    from app.services.universal_evidence import build_graph
    from app.services import cxr_research

    base = universal_catalogue.bundle()
    entry = next((e for e in base["entries"] if e["kind"] == "organ" and e["id"] == organ_id), None)
    if not entry:
        raise UnknownOrganError(organ_id)
    try:
        hierarchy = universal_structures.registry(base=base, models=[])["nodes"]
    except (KeyError, OSError, ValueError, TypeError):
        hierarchy = {}
    pattern = _mention_pattern(entry, hierarchy)
    try:
        models = {m["model_id"]: m for m in universal_catalogue._registry_models()}
        registry_available = True
    except RegistryConfigurationError:
        models, registry_available = {}, False
    targets = {(t["model_id"], t["target"]) for t in entry["model_targets"]}
    graph = build_graph(case, db)
    nodes = {node["id"]: node for node in graph["nodes"]}
    items = []
    count = 0
    truncated = graph["truncated"]
    for node in graph["nodes"]:
        if node["kind"] not in {"statement", "measurement", "finding"} or not node["details"].get("active_evidence"):
            continue
        finding = nodes.get(f"finding:{node['finding_id']}")
        source = nodes.get(f"upload:{node['source_file_id']}")
        if (not finding or not source or not finding["details"].get("active_evidence") or finding["details"].get("is_demo")
                or finding["review_status"] in {"NOT_RUN", "UNASSOCIATED"}
                or not source["details"].get("active_evidence") or source["details"].get("duplicate_of")
                or not SHA256.fullmatch(str(source["details"].get("sha256", "")))):
            continue
        citation = _citation(node, finding, source)
        modality = finding["details"].get("linked_modality")
        if node["kind"] in {"statement", "measurement"} and modality == "REPORT" and finding["details"]["report_source_consistent"]:
            rows = _mentions(node, entry, pattern, citation)
        elif node["kind"] == "finding" and modality == "IMAGE":
            provenance = node["details"].get("model_provenance", {})
            model_id, digest = provenance.get("model_id"), provenance.get("checkpoint_sha256")
            model = models.get(model_id) if isinstance(model_id, str) else None
            if not model or not isinstance(digest, str) or not SHA256.fullmatch(digest):
                continue
            expected = (model.get("artifact_bundle") or {}).get("checkpoint_sha256")
            if model_id == cxr_research.MODEL_ID:
                expected = cxr_research.WEIGHT_SHA256["classifier"]
            output_type = node["details"].get("native_output_type")
            if digest != expected or model["task"] not in OUTPUT_TASKS.get(output_type, set()):
                continue
            truncated |= bool(node["details"].get("native_output_labels_truncated"))
            rows = ({**citation, "kind": "MODEL_OUTPUT_TARGET", "label": label,
                     "model_id": model_id, "checkpoint_sha256": digest, "laterality": entry.get("laterality")}
                    for label in node["details"].get("native_output_labels", [])
                    if (model_id, label) in targets and label in model.get("supported_classes", []))
        else:
            continue
        for match in rows:
            count += 1
            if len(items) < limit:
                items.append(match)
    return {
        "schema_version": "medtwin.organ-case-evidence.v1", "organ_id": organ_id, "case_id": case.id,
        "graph_version": graph["data_version"], "total_matches": count, "items": items,
        "truncated": truncated or count > limit, "limit": limit, "model_registry_available": registry_available,
        "source_offset_space": "PERSISTED_REPORT_TEXT_CHARACTERS",
        "notice": "Matches use current source-cited report excerpts and selected native image outputs with verified "
                  "model identity. Assertion and review describe the cited record. Counts cover the bounded graph.",
    }
