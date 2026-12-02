"""Hash-bound operation-specific rights evidence. A display licence never authorizes an operation."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
from datetime import date

STATES = {"VERIFIED", "RESTRICTED_RESEARCH_ONLY", "ATTRIBUTION_REQUIRED", "NON_COMMERCIAL", "REDISTRIBUTION_PROHIBITED", "UNVERIFIED", "REVIEW_REQUIRED"}
KINDS = {"code", "dataset", "annotations", "weights", "anatomy_asset"}
PERMISSIONS = {"research": "research_use", "training": "training_use", "commercial": "commercial_use", "redistribution": "redistribution_allowed"}
FIELDS = ("resource_id", "resource_type", "name", "upstream_url", "version_or_commit", "source_author", "copyright_holder",
          "licence_name", "licence_spdx", "licence_url", "rights_evidence", "file_hash", "attribution_required", "commercial_use",
          "research_use", "training_use", "modification_allowed", "redistribution_allowed", "share_alike_required", "privacy_restrictions",
          "model_weights_restrictions", "reviewer", "review_date", "approval_status")


def validate_inventory(payload: dict) -> dict:
    if payload.get("schema_version") != "medtwin.rights.v1" or not isinstance(payload.get("resources"), list):
        raise ValueError("RIGHTS_SCHEMA_INVALID")
    seen = set()
    for resource in payload["resources"]:
        if not isinstance(resource, dict) or any(key not in resource for key in FIELDS):
            raise ValueError("RIGHTS_FIELDS_MISSING")
        if not isinstance(resource["resource_id"], str) or not resource["resource_id"] or resource["resource_id"] in seen:
            raise ValueError("RIGHTS_ID_INVALID_OR_DUPLICATE")
        seen.add(resource["resource_id"])
        if resource["resource_type"] not in KINDS or resource["approval_status"] not in STATES:
            raise ValueError("RIGHTS_STATE_INVALID")
        for key in (*PERMISSIONS.values(), "modification_allowed", "attribution_required", "share_alike_required"):
            if resource[key] is not None and type(resource[key]) is not bool:
                raise ValueError("RIGHTS_PERMISSION_MUST_BE_BOOLEAN_OR_NULL")
        if not isinstance(resource["rights_evidence"], list):
            raise ValueError("RIGHTS_EVIDENCE_INVALID")
    return payload


def operation_gate(resources: list[dict], requirements: list[dict], operation: str, root: Path) -> dict:
    blockers = []
    if not isinstance(requirements, list) or not requirements or any(not isinstance(r, dict) for r in requirements):
        return {"allowed": False, "operation": operation, "blockers": ["RIGHTS_REQUIREMENTS_MISSING"], "clinical_approval": False}
    try:
        validate_inventory({"schema_version": "medtwin.rights.v1", "resources": resources})
        permission = PERMISSIONS[operation]
        for required in requirements:
            matches = [r for r in resources if r["resource_id"] == required.get("resource_id")]
            if len(matches) != 1:
                blockers.append("LICENSE_NOT_VERIFIED"); continue
            resource = matches[0]
            digest = required.get("sha256")
            if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest) or resource["file_hash"] != digest:
                blockers.append("RIGHTS_RESOURCE_HASH_MISMATCH")
            state = resource["approval_status"]
            if state in {"UNVERIFIED", "REVIEW_REQUIRED"} or not resource["reviewer"] or not resource["review_date"]:
                blockers.append("LICENSE_NOT_VERIFIED")
            elif resource["review_date"]:
                date.fromisoformat(resource["review_date"][:10])
            if resource[permission] is not True:
                blockers.append({"training": "DATASET_USE_NOT_AUTHORIZED", "commercial": "COMMERCIAL_USE_RESTRICTED", "redistribution": "REDISTRIBUTION_NOT_PERMITTED"}.get(operation, "LICENSE_NOT_VERIFIED"))
            terms = str(resource["licence_spdx"] or resource["licence_name"] or "").upper()
            if operation == "commercial" and (state in {"NON_COMMERCIAL", "RESTRICTED_RESEARCH_ONLY"} or "BY-NC" in terms or "NON-COMMERCIAL" in terms):
                blockers.append("COMMERCIAL_USE_RESTRICTED")
            if operation == "redistribution" and state == "REDISTRIBUTION_PROHIBITED":
                blockers.append("REDISTRIBUTION_NOT_PERMITTED")
            restrictions = str(resource["model_weights_restrictions"] or "").upper()
            if operation == "redistribution" and restrictions in {"NO_REDISTRIBUTION", "REDISTRIBUTION_PROHIBITED"}:
                blockers.append("REDISTRIBUTION_NOT_PERMITTED")
            if operation == "commercial" and restrictions in {"NON_COMMERCIAL", "RESEARCH_ONLY"}:
                blockers.append("COMMERCIAL_USE_RESTRICTED")
            privacy = resource["privacy_restrictions"]
            if resource["resource_type"] in {"dataset", "annotations"} and operation in {"research", "training", "commercial", "redistribution"}:
                if privacy is None or (privacy != "NONE" and resource.get("privacy_review_status") != "VERIFIED_FOR_DECLARED_USE"):
                    blockers.append("PRIVACY_REVIEW_REQUIRED")
            if not resource["rights_evidence"]: blockers.append("RIGHTS_EVIDENCE_MISSING")
            for evidence in resource["rights_evidence"]:
                path = (root / evidence["path"]).resolve()
                if not path.is_relative_to(root.resolve()) or not path.is_file() or path.stat().st_size > 8 * 1024**2:
                    blockers.append("RIGHTS_EVIDENCE_UNAVAILABLE"); continue
                if hashlib.sha256(path.read_bytes()).hexdigest() != evidence.get("sha256"):
                    blockers.append("RIGHTS_EVIDENCE_HASH_MISMATCH")
            if resource["attribution_required"] and not resource.get("attribution_text"):
                blockers.append("ATTRIBUTION_REQUIRED")
    except (ValueError, KeyError, TypeError, OSError):
        blockers.append("RIGHTS_SCHEMA_INVALID")
    return {"allowed": not blockers, "operation": operation, "blockers": sorted(set(blockers)), "clinical_approval": False}


def gate_file(path: Path, requirements: list[dict], operation: str, root: Path, *, required_types=()) -> dict:
    try:
        if path.stat().st_size > 8 * 1024**2: raise ValueError("Inventory too large")
        payload = validate_inventory(json.loads(path.read_text(encoding="utf-8")))
        result = operation_gate(payload["resources"], requirements, operation, root)
        selected = {r["resource_type"] for r in payload["resources"] if any(isinstance(q, dict) and q.get("resource_id") == r["resource_id"] for q in (requirements if isinstance(requirements, list) else []))}
        if set(required_types) - selected:
            result["blockers"].append("RIGHTS_COMPONENTS_MISSING"); result["allowed"] = False
        return result
    except (OSError, ValueError, TypeError):
        return {"allowed": False, "operation": operation, "blockers": ["RIGHTS_INVENTORY_UNAVAILABLE"], "clinical_approval": False}
