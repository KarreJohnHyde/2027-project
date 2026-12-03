"""Align native research outputs with source statements within the same examination."""
from __future__ import annotations

from collections import defaultdict
from itertools import product
from math import isfinite

from app.services.cxr_research import MODEL_ID as CHEST_MODEL, REPORT_ENTITIES

GASTROVISION_MODEL = "gi_gastrovision_27class_classifier"


def current_comparison_provenance(provenance: dict | None) -> dict | None:
    """Preserve original inference bytes while withholding embedded, case-wide report snapshots in current views."""
    output = provenance.get("output") if provenance else None
    if isinstance(output, dict) and output.get("type") == "chest_radiograph_findings":
        return {**provenance, "output": {**output, "report_comparison": [], "report_comparison_source": "LIVE_CASE_CONCORDANCE"}}
    return provenance


def _score(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1 and isfinite(value)


def _gastrovision_claim(output: dict) -> list[dict]:
    if output.get("top_class") != "Esophagitis" or output.get("weak", False) is not False:
        return []
    content = output.get("input_content_check")
    distribution = content.get("distribution") if isinstance(content, dict) else None
    if not isinstance(distribution, dict) or distribution.get("status") != "PASSED":
        return []
    score = output.get("top_probability")
    classes = output.get("classes")
    if not _score(score) or not isinstance(classes, list) or len(classes) != 27:
        return []
    seen = set()
    for item in classes:
        if not isinstance(item, dict):
            return []
        label, probability = item.get("class"), item.get("probability")
        if not isinstance(label, str) or not label or label in seen or not _score(probability):
            return []
        if (label == "Esophagitis" and probability != score) or (label != "Esophagitis" and probability >= score):
            return []
        seen.add(label)
    if "Esophagitis" not in seen:
        return []
    return [{"label": "Esophagitis", "terms": ["esophagitis"], "systems": ["intestines"], "positive": True,
             "reading": "Highest-scoring image class", "score": score}]


def native_claims(model_id: str, output: dict) -> list[dict]:
    """Only explicitly mapped output types and labels have comparison semantics."""
    if model_id == CHEST_MODEL and output.get("type") == "chest_radiograph_findings":
        claims = []
        findings = output.get("findings")
        if not isinstance(findings, list):
            return []
        for result in findings:
            if not isinstance(result, dict):
                continue
            name = result.get("finding")
            above = result.get("above_operating_point")
            score = result.get("score")
            if (not isinstance(name, str) or name not in REPORT_ENTITIES or result.get("weak") is not False
                    or type(above) is not bool or not _score(score)):
                continue
            terms, systems = REPORT_ENTITIES[name]
            claims.append({"label": name, "terms": terms, "systems": systems, "positive": above,
                           "reading": "Above operating point" if above else "Below operating point", "score": score})
        return claims

    if model_id == GASTROVISION_MODEL and output.get("type") == "classification":
        return _gastrovision_claim(output)

    if model_id == "gi_kvasir_v2_classifier" and output.get("type") == "classification":
        name = output.get("top_class")
        terms = {"polyps": "polyp", "esophagitis": "esophagitis"}
        if isinstance(name, str) and name in terms and _score(output.get("top_probability")):
            return [{"label": name, "terms": [terms[name]], "systems": ["intestines"], "positive": True,
                     "reading": "Highest-scoring image class", "score": output["top_probability"]}]

    if (model_id == "bone_fracture_detector" and output.get("type") == "detection"
            and output.get("class") == "fracture" and isinstance(output.get("boxes"), list)):
        scores = [box["score"] for box in output["boxes"] if isinstance(box, dict)
                  and box.get("above_display_threshold") is True and _score(box.get("score"))]
        if scores:
            return [{"label": "fracture", "terms": ["fracture"], "systems": ["skeletal"], "positive": True,
                     "reading": "Detection above display threshold", "score": max(scores)}]
    return []


def align(nodes: dict, maximum: int) -> tuple[list[dict], bool]:
    """Pair all eligible opposing assertions separately. Each output cites both sources."""
    statements = defaultdict(list)
    for node in nodes.values():
        detail = node.get("details", {})
        if (node["kind"] != "statement" or not detail.get("active_evidence") or not node.get("examination_id")
                or detail.get("source_modality") != "REPORT" or detail.get("experiencer") != "PATIENT"
                or detail.get("temporality") != "CURRENT" or detail.get("certainty") not in ("CERTAIN", "DEFINITE")
                or node["assertion"] not in ("AFFIRMED", "NEGATED") or not node.get("source_span")
                or detail.get("category") not in ("FINDING", "CONDITION")
                or detail.get("laterality") or detail.get("correction_state") == "CORRECTION_PROPOSED"):
            continue
        # Native image labels have no patient-space site or side. A narrower
        # report assertion cannot be compared with a whole-image prediction.
        if detail.get("anatomical_site"):
            continue
        key = (node["examination_id"], node["label"].casefold(), detail.get("anatomy_system"))
        statements[key].append(node)

    items = []
    for node in nodes.values():
        detail = node.get("details", {})
        if node["kind"] != "finding" or not node.get("examination_id") or not detail.get("active_evidence"):
            continue
        for claim in detail.get("comparable_model_outputs", []):
            for term, system in product(claim["terms"], claim["systems"]):
                for report in statements.get((node["examination_id"], term, system), ()):
                    if report["details"]["source_file_sha256"] == detail["source_file_sha256"]:
                        continue
                    if len(items) >= maximum:
                        return items, True
                    discordant = claim["positive"] != (report["assertion"] == "AFFIRMED")
                    items.append({"report_statement_id": int(report["id"].split(":")[1]),
                                  "model_finding_id": node["finding_id"], "model_run_id": detail["run_id"],
                                  "examination_id": node["examination_id"], "report_upload_id": report["source_file_id"],
                                  "model_upload_id": node["source_file_id"], "report_page": report.get("source_page"),
                                  "report_quote": report["source_span"], "finding_category": detail["category"],
                                  "report_entity": report["label"], "report_status": report["assertion"],
                                  "model_id": detail["model_provenance"]["model_id"], "model_label": claim["label"],
                                  "model_reading": claim["reading"], "score": claim["score"], "is_discordant": discordant,
                                  "review_flag": "REVIEW_DISCORDANCE" if discordant else "CONCORDANT",
                                  "notes": "Same-examination research comparison. Clinical confirmation requires independent review.",
                                  "neither_source_overwritten": True})
    return items, False
