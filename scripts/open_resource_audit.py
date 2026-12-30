"""Strict open-resource audit for MedTwin: licence policy, fail-closed status, model lineage and release check.

The owner's open-resource directive (11 December 2026) admits only openly licensed resources to the active release:
CC0-1.0, CC-BY-3.0, CC-BY-4.0, MIT, Apache-2.0, BSD-2-Clause and BSD-3-Clause; CC-BY-SA-4.0, ODC-By-1.0 and ODbL-1.0 once their
attribution and share-alike obligations are documented. Research-only, non-commercial, no-derivatives, no-redistribution,
proprietary and unknown terms are quarantined. An owner authorisation never makes a resource open.

A resource is VERIFIED_OPEN_REUSE only when hash-bound publisher evidence supports the recorded terms and provenance.
Dataset integrity, privacy, training eligibility and runtime compatibility are evaluated independently.

Usage:
  python -m scripts.open_resource_audit write              regenerate docs/open-resources/
  python -m scripts.open_resource_audit check              exit 1 if the committed reports are stale
  python -m scripts.open_resource_audit validate-release   exit 1 if any active resource or model lineage is not open
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

# The documented entry point is `python scripts/open_resource_audit.py`; backend.app.* helpers need the repository root.
_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

POLICY_VERSION = "medtwin.open-resource-policy.v2"
REPORT_DIR = Path("docs/open-resources")
EVIDENCE_MANIFEST = Path("rights_registry/open_licence_evidence.json")
ALIASES = Path("rights_registry/dataset_lineage_aliases.json")
REPLACEMENT_LEADS = Path("rights_registry/open_resource_replacement_leads.json")
WEIGHT_EVIDENCE = Path("rights_registry/open_weight_evidence.json")
STRICT_RELEASE_MANIFEST = Path("rights_registry/open_release_resources.json")
PUBLIC_DOMAIN = "LicenseRef-Public-Domain"
SHA256 = re.compile(r"[a-f0-9]{64}")

# Licence policy classes.
OPEN_PERMISSIVE = "OPEN_PERMISSIVE"
OPEN_CONDITIONAL = "OPEN_CONDITIONAL"
NOT_IN_POLICY = "NOT_IN_POLICY"
RESTRICTED = "RESTRICTED"
UNKNOWN = "UNKNOWN"

# Resource statuses (owner's reuse directive vocabulary).
VERIFIED_OPEN_REUSE = "VERIFIED_OPEN_REUSE"
VERIFY_EXISTING_LICENCE = "VERIFY_EXISTING_LICENCE"
QUARANTINE_RESTRICTED = "QUARANTINE_RESTRICTED"
BLOCKED_UNVERIFIABLE = "BLOCKED_UNVERIFIABLE"

# Model lineage statuses.
OPEN_LINEAGE = "OPEN_LINEAGE"
BLOCKED_LINEAGE = "BLOCKED_LINEAGE"

PERMISSIVE_SPDX = {"CC0-1.0", "CC-BY-3.0", "CC-BY-4.0", "MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"}
CONDITIONAL_SPDX = {"CC-BY-SA-4.0", "ODC-By-1.0", "ODbL-1.0"}
SHARE_ALIKE_SPDX = {"CC-BY-SA-4.0", "ODbL-1.0"}
# Mirror the raw registry states accepted by model_inference.research_gate.
SERVING_MODEL_STATUSES = {"READY_UNVALIDATED", "VALIDATED"}

_RESTRICTION_PATTERNS = (
    (re.compile(r"\bnon[- ]?commercial\b", re.IGNORECASE), "NON_COMMERCIAL"),
    (re.compile(r"commercial use (?:requires|forbidden|prohibited|not permitted)", re.IGNORECASE), "COMMERCIAL_USE_RESTRICTED"),
    (re.compile(r"\bresearch(?: and educational)?(?: purposes)? only\b|\bresearch[- ]only\b", re.IGNORECASE), "RESEARCH_ONLY"),
    (re.compile(r"\b(?:academic|educational)(?: purposes)?[- ]only\b", re.IGNORECASE), "RESEARCH_ONLY"),
    (re.compile(r"research use agreement", re.IGNORECASE), "RESEARCH_USE_AGREEMENT"),
    (re.compile(r"\bno redistribution\b|redistribution (?:prohibited|not permitted)", re.IGNORECASE), "NO_REDISTRIBUTION"),
    (re.compile(r"\bno[- ]derivatives?\b", re.IGNORECASE), "NO_DERIVATIVES"),
    (re.compile(r"\bproprietary\b|\ball rights reserved\b|\bnot (?:in|part of) (?:the )?public domain\b",
                re.IGNORECASE), "PROPRIETARY"),
)
_ADDITIONAL_TERMS = re.compile(r"usage policy|use policy|data use agreement|terms of (?:use|access)", re.IGNORECASE)
_CC = re.compile(r"\bcc[- ]?(by(?:[- ](?:nc|nd|sa))*)[- ]?v?(\d\.\d)\b", re.IGNORECASE)
_CC_LONG = re.compile(r"creative commons attribution((?:[- ](?:non-?commercial|share-?alike|no-?derivatives|no-?derivs))*)\s+(\d\.\d)", re.IGNORECASE)
_CC_LONG_PARTS = {"noncommercial": "NC", "non-commercial": "NC", "sharealike": "SA", "share-alike": "SA",
                  "noderivatives": "ND", "no-derivatives": "ND", "noderivs": "ND", "no-derivs": "ND"}
_CC_SPDX = re.compile(r"^cc-(by(?:-(?:nc|nd|sa))*)-(\d\.\d)$", re.IGNORECASE)
_SIMPLE = (
    (re.compile(r"\bcc0\b|creative commons zero", re.IGNORECASE), "CC0-1.0"),
    (re.compile(r"open data commons attribution|\bodc[- ]?by\b", re.IGNORECASE), "ODC-By-1.0"),
    (re.compile(r"open database licen[cs]e|\bodbl\b", re.IGNORECASE), "ODbL-1.0"),
    (re.compile(r"\bpddl\b|public domain dedication and licen[cs]e", re.IGNORECASE), "PDDL-1.0"),
    (re.compile(r"\bapache(?: licen[cs]e)?[- ,]*(?:v(?:ersion)?\s*)?2(?:\.0)?\b", re.IGNORECASE), "Apache-2.0"),
    (re.compile(r"\bbsd[- ]?3[- ]?clause\b|\bbsd 3\b", re.IGNORECASE), "BSD-3-Clause"),
    (re.compile(r"\bbsd[- ]?2[- ]?clause\b|\bbsd 2\b", re.IGNORECASE), "BSD-2-Clause"),
    (re.compile(r"^\s*mit(?: licen[cs]e)?\s*$|\bmit licen[cs]e\b", re.IGNORECASE), "MIT"),
)


@dataclass(frozen=True)
class LicenceAssessment:
    text: str
    spdx: str | None
    policy_class: str
    reasons: tuple[str, ...]
    additional_terms: bool


def _cc_spdx(kind: str, version: str) -> str:
    parts = [p.upper() for p in re.split(r"[- ]", kind) if p]
    return "CC-" + "-".join(parts) + "-" + version


def normalise_spdx(identifier: str | None) -> str | None:
    """Map a licence identifier or URL (DataCite rightsIdentifier, Zenodo licence id) to SPDX form."""
    if not identifier:
        return None
    value = str(identifier).strip()
    url = re.search(r"creativecommons\.org/(?:licenses|licences)/([a-z-]+)/(\d\.\d)", value, re.IGNORECASE)
    if url:
        return _cc_spdx(url.group(1), url.group(2))
    if re.search(r"creativecommons\.org/publicdomain/zero", value, re.IGNORECASE):
        return "CC0-1.0"
    match = _CC_SPDX.match(value)
    if match:
        return _cc_spdx(match.group(1), match.group(2))
    lowered = value.lower()
    if lowered == PUBLIC_DOMAIN.lower():
        return PUBLIC_DOMAIN
    for known in (*PERMISSIVE_SPDX, *CONDITIONAL_SPDX, "PDDL-1.0"):
        if lowered == known.lower():
            return known
    return assess_licence(value).spdx


def assess_licence(text: str | None) -> LicenceAssessment:
    """Classify a recorded licence statement. Restrictions win over any open identifier named alongside them."""
    raw = (text or "").strip()
    reasons: list[str] = []
    spdx = None
    cc = _CC.search(raw)
    long_cc = _CC_LONG.search(raw)
    if cc:
        spdx = _cc_spdx(cc.group(1), cc.group(2))
    elif long_cc:
        parts = [_CC_LONG_PARTS[p.lower()] for p in re.findall(r"[a-z-]+", long_cc.group(1), re.IGNORECASE) if p.lower() in _CC_LONG_PARTS]
        spdx = "-".join(["CC-BY", *parts, long_cc.group(2)])
    else:
        for pattern, identifier in _SIMPLE:
            if pattern.search(raw):
                spdx = identifier
                break
    for pattern, reason in _RESTRICTION_PATTERNS:
        if pattern.search(raw) and reason not in reasons:
            reasons.append(reason)
    if spdx and re.search(r"-(NC|ND)(-|$)", spdx):
        reasons.append("NON_COMMERCIAL" if "-NC" in spdx else "NO_DERIVATIVES")
    additional = bool(_ADDITIONAL_TERMS.search(raw)) and spdx is not None
    if reasons:
        return LicenceAssessment(raw, spdx, RESTRICTED, tuple(dict.fromkeys(reasons)), additional)
    if spdx in PERMISSIVE_SPDX:
        policy_class = OPEN_PERMISSIVE
    elif spdx in CONDITIONAL_SPDX:
        policy_class = OPEN_CONDITIONAL
    elif spdx:
        policy_class = NOT_IN_POLICY
        reasons.append("LICENCE_NOT_IN_OPEN_POLICY")
    elif re.search(r"no restrictions|public domain", raw, re.IGNORECASE):
        policy_class = NOT_IN_POLICY
        reasons.append("CUSTOM_TERMS_NOT_IN_OPEN_POLICY")
    else:
        policy_class = UNKNOWN
        reasons.append("LICENCE_UNKNOWN")
    return LicenceAssessment(raw, spdx, policy_class, tuple(reasons), additional)


def extract_evidence_licences(payload: object) -> set[str]:
    """Licences a publisher metadata snapshot states (DataCite rightsList, Zenodo metadata.license, or a plain field)."""
    found: set[str] = set()
    licence_keys = {"license", "licence", "License", "rightsList"}
    value_keys = {"id", "url", "identifier", "name", "rights", "rightsIdentifier", "rightsUri"}

    def add(value: object) -> None:
        if not isinstance(value, str):
            return
        if assess_licence(value).policy_class == RESTRICTED:
            found.add(RESTRICTED)
        spdx = normalise_spdx(value)
        if spdx:
            found.add(spdx)

    def visit(node: object, in_licence: bool) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                inside = in_licence or key in licence_keys
                if key in licence_keys and isinstance(value, str) or inside and key in value_keys:
                    add(value)
                visit(value, inside)
        elif isinstance(node, list):
            for item in node:
                visit(item, in_licence)

    visit(payload, False)
    return found


class _PublisherHTML(HTMLParser):
    """Extract visible text while excluding scripts, styles and metadata."""

    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.hidden: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.hidden is None and tag in {"script", "style", "template", "head"}:
            self.hidden = tag
        if self.hidden is None and tag in {"p", "div", "li", "td", "th", "br"}:
            self.text.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = None

    def handle_data(self, data: str) -> None:
        if self.hidden is None:
            self.text.append(data)


_EVIDENCE_EXTENSIONS = {"json": ".json", "html": ".html", "text": ".txt"}


def _document_licences(data: bytes, document_format: str, statement: str | None) -> set[str]:
    """Confirm a reviewed statement in the hashed document or read structured legacy evidence."""
    content = data.decode("utf-8-sig")
    if document_format == "json":
        licences = extract_evidence_licences(json.loads(content))
        if statement is None:
            return licences
        if (not isinstance(statement, str) or assess_licence(statement).policy_class == RESTRICTED
                or " ".join(statement.split()) not in " ".join(content.split())):
            return set()
        return licences
    if document_format == "html":
        parser = _PublisherHTML()
        parser.feed(content)
        parser.close()
        content = "".join(parser.text)
    elif document_format != "text":
        return set()
    if not isinstance(statement, str) or not statement.strip():
        return set()
    if " ".join(statement.split()) not in " ".join(content.split()):
        return set()
    assessment = assess_licence(statement)
    if assessment.policy_class == RESTRICTED:
        return set()
    if assessment.spdx:
        return {assessment.spdx}
    return {PUBLIC_DOMAIN} if re.search(r"\bpublic domain\b", statement, re.IGNORECASE) else set()


def _publisher_metadata_complete(evidence: dict, *, licence_required: bool = True) -> bool:
    fields = ("evidence_url", "retrieved_on", "publisher", "resource_version")
    if licence_required:
        fields += ("licence_text",)
    if not all(isinstance(evidence.get(key), str) and evidence[key].strip() for key in fields):
        return False
    try:
        url = urlsplit(evidence["evidence_url"])
        retrieved = date.fromisoformat(evidence["retrieved_on"])
    except ValueError:
        return False
    return bool(url.scheme == "https" and url.hostname and url.username is None
                and retrieved.isoformat() == evidence["retrieved_on"])


# Platforms where the uploader, not the image publisher, sets the licence label (owner policy: no unverified mirrors).
COMMUNITY_UPLOAD_HOSTS = ("universe.roboflow.com", "kaggle.com")


def _community_upload(evidence: dict) -> bool:
    host = (urlsplit(str(evidence.get("evidence_url") or "")).hostname or "").lower().rstrip(".")
    return any(host == item or host.endswith("." + item) for item in COMMUNITY_UPLOAD_HOSTS)


def _upstream_source_rights_verified(evidence: dict, root: Path) -> bool:
    """The original publisher's own open licence: stated by a hashed document, for a publisher a second one confirms.

    Anyone can assert to be the publisher of a mirror, so `publisher_identity` names another hashed document, such as
    the dataset authors' paper, that contains both the publisher's name and the upstream address.
    """
    upstream = evidence.get("upstream_source")
    if not isinstance(upstream, dict) or upstream.get("rights_outcome") != "VERIFIED_OPEN":
        return False
    if not _publisher_metadata_complete(upstream) or _community_upload(upstream):
        return False
    assessment = assess_licence(upstream.get("licence_text"))
    if assessment.policy_class not in (OPEN_PERMISSIVE, OPEN_CONDITIONAL) or _hashed_document(upstream, root) is None:
        return False
    try:
        stated = _document_licences((root / upstream["evidence_path"]).read_bytes(), upstream.get("document_format", "text"),
                                    upstream["licence_text"])
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    identity = upstream.get("publisher_identity")
    if stated != {assessment.spdx} or not isinstance(identity, dict) \
            or identity.get("evidence_sha256") == upstream["evidence_sha256"]:
        return False
    document = _hashed_document(identity, root) or ""
    return upstream["publisher"].strip() in document and _contains_reference(document, upstream["evidence_url"])


def _check_evidence(assessment: LicenceAssessment, evidence: dict | None, root: Path) -> list[str]:
    if not evidence:
        return ["LICENCE_EVIDENCE_MISSING"]
    blockers: list[str] = []
    resolved_root = root.resolve()
    try:
        path = (resolved_root / str(evidence["evidence_path"])).resolve()
        inside = path.is_relative_to(resolved_root)
    except (KeyError, OSError, ValueError):
        return ["LICENCE_EVIDENCE_UNAVAILABLE"]
    if not inside or not path.is_file() or path.stat().st_size > 4 * 1024**2:
        return ["LICENCE_EVIDENCE_UNAVAILABLE"]
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != evidence.get("evidence_sha256"):
        return ["LICENCE_EVIDENCE_HASH_MISMATCH"]
    claimed = normalise_spdx(evidence.get("licence_spdx"))
    if claimed != assessment.spdx:
        blockers.append("LICENCE_EVIDENCE_CONTRADICTS_REGISTRY")
    try:
        stated = _document_licences(data, evidence.get("document_format", "json"), evidence.get("licence_text"))
    except (TypeError, UnicodeDecodeError, json.JSONDecodeError):
        stated = set()
    if not claimed or stated != {claimed}:
        blockers.append("LICENCE_EVIDENCE_DOES_NOT_STATE_LICENCE")
    if ("document_format" in evidence and not _publisher_metadata_complete(evidence)
            or not evidence.get("evidence_url") or not evidence.get("retrieved_on")):
        blockers.append("LICENCE_EVIDENCE_PROVENANCE_INCOMPLETE")
    if evidence.get("evidence_kind") == "publisher_excerpt" and not re.fullmatch(
        r"[a-f0-9]{64}", str(evidence.get("source_document_sha256"))
    ):
        blockers.append("LICENCE_EVIDENCE_PROVENANCE_INCOMPLETE")
    if evidence.get("evidence_kind") == "in_archive" and evidence.get("archive_authenticity_verified") is not True:
        blockers.append("ARCHIVE_AUTHENTICITY_NOT_VERIFIED")
    if _community_upload(evidence) and not _upstream_source_rights_verified(evidence, root):
        blockers.append("UPSTREAM_SOURCE_RIGHTS_UNVERIFIED")
    if assessment.additional_terms and evidence.get("additional_terms_reviewed") is not True:
        blockers.append("ADDITIONAL_TERMS_NOT_REVIEWED")
    if assessment.policy_class == OPEN_CONDITIONAL:
        obligations = evidence.get("obligations") or {}
        if not obligations.get("attribution"):
            blockers.append("ATTRIBUTION_OBLIGATIONS_NOT_DOCUMENTED")
        if assessment.spdx in SHARE_ALIKE_SPDX and not obligations.get("share_alike"):
            blockers.append("SHARE_ALIKE_OBLIGATIONS_NOT_DOCUMENTED")
    return blockers


def resource_status(assessment: LicenceAssessment, *, in_use: bool, evidence: dict | None, root: Path) -> tuple[str, list[str]]:
    """Fail-closed status for one resource."""
    if assessment.policy_class == RESTRICTED:
        return QUARANTINE_RESTRICTED, list(assessment.reasons)
    if assessment.policy_class == UNKNOWN:
        return (QUARANTINE_RESTRICTED if in_use else BLOCKED_UNVERIFIABLE), list(assessment.reasons)
    if evidence and evidence.get("additional_terms_outcome") == "RESTRICTIVE":
        return QUARANTINE_RESTRICTED, list(evidence.get("additional_terms_reasons") or ["ADDITIONAL_TERMS_RESTRICTIVE"])
    if assessment.policy_class == NOT_IN_POLICY:
        if evidence and evidence.get("licence_spdx") == PUBLIC_DOMAIN and re.search(
            r"\bpublic domain\b", assessment.text, re.IGNORECASE
        ):
            public_domain = evidence.get("public_domain")
            if not isinstance(public_domain, dict) or not (
                public_domain.get("basis") and public_domain.get("jurisdiction")
                and public_domain.get("third_party_rights_reviewed") is True
            ):
                return VERIFY_EXISTING_LICENCE, ["PUBLIC_DOMAIN_BASIS_NOT_VERIFIED"]
            verified = LicenceAssessment(assessment.text, PUBLIC_DOMAIN, OPEN_PERMISSIVE, assessment.reasons,
                                         assessment.additional_terms)
            blockers = _check_evidence(verified, evidence, root)
            return (VERIFY_EXISTING_LICENCE, blockers) if blockers else (VERIFIED_OPEN_REUSE, [])
        return VERIFY_EXISTING_LICENCE, list(assessment.reasons)
    blockers = _check_evidence(assessment, evidence, root)
    return (VERIFY_EXISTING_LICENCE, blockers) if blockers else (VERIFIED_OPEN_REUSE, [])


def _archive_integrity(dataset: dict, evidence: dict | None) -> str:
    receipt = (evidence or {}).get("archive_integrity_receipt")
    if not isinstance(receipt, dict):
        return "NOT_ASSESSED"
    if (receipt.get("archive") == dataset.get("archive")
            and receipt.get("local_sha256") == dataset.get("source_sha256")
            and re.fullmatch(r"[a-f0-9]{64}", str(receipt.get("local_sha256")))
            and re.fullmatch(r"[a-f0-9]{32}", str(receipt.get("publisher_md5")))
            and re.fullmatch(r"[a-f0-9]{64}", str(receipt.get("publisher_checksum_document_sha256")))
            and receipt.get("publisher_checksum_source") and receipt.get("verified_on")
            and type(receipt.get("bytes")) is int and receipt["bytes"] > 0):
        return "PUBLISHER_ARCHIVE_MATCH_RECORDED"
    return "ARCHIVE_RECEIPT_CONTRADICTS_REGISTRY"


def dataset_row(dataset: dict, *, evidence_by_id: dict[str, dict], root: Path, used_by_models: tuple[str, ...] = ()) -> dict:
    licence = dataset.get("license") or {}
    assessment = assess_licence(licence.get("name"))
    tasks = dataset.get("tasks") or []
    in_use = bool(used_by_models) or any(task.get("training_eligible") for task in tasks)
    evidence = evidence_by_id.get(dataset["id"])
    status, blockers = resource_status(assessment, in_use=in_use, evidence=evidence, root=root)
    return {
        "resource_id": dataset["id"],
        "resource_type": "dataset",
        "resource_name": dataset.get("title") or dataset["id"],
        "modality": dataset.get("modality") or "",
        "system": dataset.get("system") or "",
        "recorded_licence": assessment.text,
        "registry_licence_status": licence.get("status") or "",
        "upstream_url": licence.get("source") or "",
        "licence_spdx": assessment.spdx or (evidence["licence_spdx"] if status == VERIFIED_OPEN_REUSE else ""),
        "policy_class": assessment.policy_class,
        "verification_status": status,
        "blockers": blockers,
        "verification_dimensions": {
            "licence": ("VERIFIED" if status == VERIFIED_OPEN_REUSE else
                        "RESTRICTED" if status == QUARANTINE_RESTRICTED and (
                            assessment.policy_class == RESTRICTED or (evidence or {}).get("additional_terms_outcome") == "RESTRICTIVE"
                        ) else "UNVERIFIED"),
            "provenance": ("PUBLISHER_LICENCE_SOURCE_RECORDED" if status == VERIFIED_OPEN_REUSE
                           else "UNVERIFIED"),
            "integrity": _archive_integrity(dataset, evidence),
            "privacy": "NOT_ASSESSED",
            "training_eligibility": "NOT_ASSESSED",
            "runtime_compatibility": "NOT_ASSESSED",
        },
        "training_eligible_tasks": sorted(t["task_id"] for t in tasks if t.get("training_eligible")),
        "task_targets": sorted({t["target"] for t in tasks if t.get("target")}),
        "in_use": in_use,
        "used_by_models": sorted(used_by_models),
        "active_in_release": False,
    }


REPRODUCED_BASIS = "CHECKPOINT_REPRODUCED_FROM_REGISTERED_DATA"
TRAINER_REVIEW_BASIS = "TRAINER_CODE_AT_CLEAN_COMMIT"
REPRODUCTION_SCHEMA = "medtwin.checkpoint-reproduction.v1"


def _sha256_map(value: object) -> bool:
    return isinstance(value, dict) and bool(value) and all(SHA256.fullmatch(str(digest)) for digest in value.values())


def _reproduction_verified(receipt: object, model: dict) -> bool:
    """The registered checkpoint was rebuilt from new parameters with the named code and data, with no difference at all."""
    if not isinstance(receipt, dict):
        return False
    bundle, code = model.get("artifact_bundle") or {}, receipt.get("code")
    difference, compared = receipt.get("max_absolute_difference"), receipt.get("parameters_compared")
    return (receipt.get("schema") == REPRODUCTION_SCHEMA
            and receipt.get("model_id") == model["model_id"]
            and receipt.get("checkpoint_sha256") == bundle.get("checkpoint_sha256")
            and receipt.get("dataset_version") == bundle.get("dataset_version")
            and (receipt.get("method"), receipt.get("initial_state")) in {
                ("REFIT", "NEW_ESTIMATOR"), ("REPLAY", "SEEDED_RANDOM_INITIALISATION")}
            and isinstance(code, dict) and re.fullmatch(r"[0-9a-f]{40}", str(code.get("commit"))) is not None
            and _sha256_map(code.get("files_sha256")) and _sha256_map(receipt.get("source_files_sha256"))
            and type(compared) is int and compared > 0
            and type(difference) in (int, float) and difference == 0
            and receipt.get("held_out_test_evaluated") is False)


def _read_reproduction(root: Path, relative: str) -> tuple[bytes, object]:
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or path.stat().st_size > 4 * 1024**2:
        raise ValueError("reproduction receipt must be a file of at most 4 MiB in the repository")
    raw = path.read_bytes()
    return raw, json.loads(raw)


def _from_scratch_basis_verified(root: Path, record: dict, model: dict) -> bool:
    """A framework name is no basis: any estimator can be loaded and continued (independent review, 15 December 2026)."""
    if record.get("basis") == REPRODUCED_BASIS:
        reference = record.get("reproduction")
        try:
            raw, receipt = _read_reproduction(root, reference["path"])
        except (KeyError, OSError, TypeError, ValueError):
            return False
        return hashlib.sha256(raw).hexdigest() == reference.get("sha256") and _reproduction_verified(receipt, model)
    run = record.get("run")
    return (record.get("basis") == TRAINER_REVIEW_BASIS and isinstance(run, dict) and run.get("working_tree_clean") is True
            and run.get("resumed") is False and _sha256_map(record.get("trainer_files_sha256"))
            and isinstance(record.get("review_note"), str) and bool(record["review_note"].strip()))


def _training_record_matches(root: Path, receipt: dict, model: dict) -> bool:
    """Bind the initialization to the exact registered model, training data version and output."""
    try:
        path = (root / receipt["training_record_path"]).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or path.stat().st_size > 4 * 1024**2:
            return False
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != receipt.get("training_record_sha256"):
            return False
        record = json.loads(raw)
    except (KeyError, OSError, TypeError, ValueError):
        return False
    bundle = model.get("artifact_bundle") or {}
    return (isinstance(record, dict)
            and (record.get("initialization") != "FROM_SCRATCH" or _from_scratch_basis_verified(root, record, model))
            and SHA256.fullmatch(str(bundle.get("checkpoint_sha256"))) is not None
            and record.get("model_id") == model["model_id"]
            and record.get("checkpoint_sha256") == bundle["checkpoint_sha256"]
            and bool(bundle.get("dataset_version"))
            and record.get("dataset_version") == bundle["dataset_version"]
            and record.get("initialization") == receipt.get("initialization")
            and record.get("starting_weights") == [item.get("sha256") for item in receipt.get("artifacts", [])])


class _PublisherRosterHTML(_PublisherHTML):
    """Keep visible section headings and list boundaries for the roster reader."""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        super().handle_starttag(tag, attrs)
        if self.hidden is None:
            if re.fullmatch(r"h[1-6]", tag):
                self.text.append("\n" + "#" * int(tag[1]) + " ")
            elif tag == "li":
                self.text.append("\n- ")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden is None and (tag == "li" or re.fullmatch(r"h[1-6]", tag)):
            self.text.append("\n")
        super().handle_endtag(tag)


def _hashed_document(evidence: dict, root: Path) -> str | None:
    """Read a bounded, immutable publisher document from the candidate."""
    try:
        path = (root / evidence["evidence_path"]).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or path.stat().st_size > 4 * 1024**2:
            return None
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != evidence.get("evidence_sha256"):
            return None
        content = data.decode("utf-8-sig")
        if evidence.get("document_format") == "html":
            parser = _PublisherRosterHTML()
            parser.feed(content)
            parser.close()
            content = "".join(parser.text)
        return content
    except (KeyError, OSError, TypeError, ValueError):
        return None


def _contains_reference(document: str, reference: str) -> bool:
    # Avoid treating a URL or digest prefix as a release identifier.
    return re.search(r"(?<![\w/])" + re.escape(reference) + r"(?![\w/#?=&%-]|\.\w)", document) is not None


def _publisher_roster(document: str, document_format: str, weight_sha256: str) -> list[str] | None:
    """Accept an exhaustive list in a digest-bound publisher record. Prose is retained for review."""
    if document_format == "json":
        try:
            record = json.loads(document)
        except ValueError:
            return None
        if not isinstance(record, dict) or record.get("sha256") != weight_sha256:
            return None
        items = record.get("training_datasets")
        if not isinstance(items, list) or not all(isinstance(item, str) and item for item in items):
            return None
        return items
    if document_format not in {"text", "html"}:
        return None
    if not _contains_reference(document, weight_sha256):
        return None
    lines = [line.strip() for line in document.splitlines() if line.strip()]
    heading = re.compile(r"(?:#{1,6} )?(?:pre[- ]?)?training datasets:?", re.IGNORECASE)
    starts = [i for i, line in enumerate(lines) if heading.fullmatch(line)]
    if len(starts) != 1:
        return None
    items = []
    for line in lines[starts[0] + 1:]:
        if re.match(r"^#{1,6}\s", line):
            break
        item = re.fullmatch(r"[-*] (.+)", line)
        if item is None:
            return None
        items.append(item[1].strip())
    return items


def _verified_weight_datasets(artifact: dict, root: Path, sources: dict) -> bool:
    """Tie the reviewed upstream data declaration to this weight and versioned open sources."""
    refs = artifact.get("training_datasets")
    if not isinstance(refs, list) or not refs:
        return False
    # A separate model card or data manifest can carry the publisher's data declaration.
    evidence = artifact.get("training_data_evidence", artifact)
    if not isinstance(evidence, dict) or not _publisher_metadata_complete(evidence, licence_required=False):
        return False
    document = _hashed_document(evidence, root)
    roster = _publisher_roster(document or "", evidence.get("document_format", ""), artifact["sha256"])
    if not roster or len(roster) != len(set(roster)) or "training_data_statement" in artifact:
        return False
    seen = set()
    reviewed = set()
    for ref in refs:
        if not isinstance(ref, dict) or not isinstance(ref.get("dataset_id"), str):
            return False
        dataset_id = ref["dataset_id"]
        source = sources.get(dataset_id)
        identifier = ref.get("publisher_reference")
        if (not source or dataset_id in seen or not SHA256.fullmatch(str(source["sha256"]))
                or ref.get("source_sha256") != source["sha256"]
                or not isinstance(identifier, str) or identifier not in source["references"]):
            return False
        seen.add(dataset_id)
        reviewed.add(identifier)
    return reviewed == set(roster)


def _weight_blockers(model: dict, receipt: dict | None, root: Path | None, sources: dict) -> list[str]:
    if receipt is None or root is None:
        for family in ("ImageNet", "COCO", "Kinetics"):
            if re.search(rf"\b{family}", str(model.get("framework") or ""), re.IGNORECASE):
                return [f"WEIGHTS_{family.upper()}_ARTIFACT_UNVERIFIED"]
        return ["WEIGHT_LINEAGE_UNRECORDED"]
    if not isinstance(receipt, dict):
        return ["WEIGHT_ARTIFACT_EVIDENCE_INVALID"]
    artifacts = receipt.get("artifacts", [])
    if not isinstance(artifacts, list) or any(not isinstance(item, dict) for item in artifacts):
        return ["WEIGHT_ARTIFACT_EVIDENCE_INVALID"]
    if not _training_record_matches(root, receipt, model):
        return ["WEIGHT_TRAINING_RECORD_UNVERIFIED"]
    initialization = receipt.get("initialization")
    if initialization == "FROM_SCRATCH" and not artifacts:
        return []
    if initialization != "PRETRAINED" or not artifacts:
        return ["WEIGHT_INITIALIZATION_UNVERIFIED"]
    for artifact in artifacts:
        if (not isinstance(artifact.get("sha256"), str) or not SHA256.fullmatch(artifact["sha256"])
                or artifact.get("redistribution_review") != "PERMITTED_WITH_RECORDED_OBLIGATIONS"
                or artifact.get("training_data_lineage_review") != "VERIFIED_OPEN"
                or artifact.get("sha256") == (model.get("artifact_bundle") or {}).get("checkpoint_sha256")
                or not _publisher_metadata_complete(artifact)
                or artifact.get("commercial_use") is not True or artifact.get("modification_allowed") is not True
                or not _contains_reference(_hashed_document(artifact, root) or "", artifact["sha256"])):
            return ["WEIGHT_ARTIFACT_IDENTITY_OR_RIGHTS_UNVERIFIED"]
        if not _verified_weight_datasets(artifact, root, sources):
            return ["WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED"]
        assessment = assess_licence(artifact.get("licence_text"))
        status, _ = resource_status(assessment, in_use=True, evidence=artifact, root=root)
        if status != VERIFIED_OPEN_REUSE:
            return ["WEIGHT_ARTIFACT_LICENCE_UNVERIFIED"]
    return []


def _manifest_task(path: str | None) -> str | None:
    if not path:
        return None
    match = re.search(r"_derived[\\/]+datasets[\\/]+([^\\/]+)[\\/]", path)
    return match.group(1) if match else None


def _same_terms(recorded: str | None, registered: str | None) -> bool:
    left, right = assess_licence(recorded), assess_licence(registered)
    return bool(left.text) and (left.spdx, left.policy_class) == (right.spdx, right.policy_class)


def resolve_dataset(folder: str | None, owner_id: str | None, recorded_licence: str | None, task_to_dataset: dict[str, str],
                    aliases: dict | None, licence_by_dataset: dict[str, str] | None) -> tuple[str | None, list[str]]:
    """Registered dataset behind a derived manifest folder or model id. Aliases must agree with the recorded licence."""
    if folder and folder in task_to_dataset:
        target = task_to_dataset[folder]
        registered = (licence_by_dataset or {}).get(target)
        if recorded_licence and registered and not _same_terms(recorded_licence, registered):
            return target, [f"TRAINING_DATA_LICENCE_MISMATCH:{target}"]
        return target, []
    aliases = aliases or {}
    target = (aliases.get("derived_manifests") or {}).get(folder or "") or (aliases.get("models") or {}).get(owner_id or "")
    if not target:
        return None, []
    if not _same_terms(recorded_licence, (licence_by_dataset or {}).get(target)):
        return target, [f"LINEAGE_ALIAS_LICENCE_MISMATCH:{target}"]
    return target, []


def model_lineage(model: dict, task_to_dataset: dict[str, str], dataset_status: dict[str, str], *,
                  aliases: dict | None = None, licence_by_dataset: dict[str, str] | None = None,
                  weight_evidence: dict | None = None, root: Path | None = None,
                  verified_weight_sources: dict | None = None) -> dict:
    bundle = model.get("artifact_bundle") or {}
    blockers: list[str] = []
    datasets: list[str] = []
    dataset, alias_blockers = resolve_dataset(_manifest_task(bundle.get("split_manifest_path")), model["model_id"],
                                              bundle.get("dataset_license"), task_to_dataset, aliases, licence_by_dataset)
    blockers.extend(alias_blockers)
    if dataset:
        datasets.append(dataset)
    else:
        blockers.append("TRAINING_DATA_LINEAGE_UNRESOLVED")
    for dataset_id in datasets:
        if dataset_status.get(dataset_id) != VERIFIED_OPEN_REUSE:
            blockers.append(f"DATASET_NOT_VERIFIED_OPEN:{dataset_id}")
    blockers.extend(_weight_blockers(model, weight_evidence, root, verified_weight_sources or {}))
    return {
        "model_id": model["model_id"],
        "registry_status": model.get("status") or "",
        "framework": model.get("framework") or "",
        "organ": model.get("anatomy") or "",
        "task": model.get("task") or "",
        "processor_only": model.get("processor_only") is True,
        "training_datasets": datasets,
        "lineage_status": BLOCKED_LINEAGE if blockers else OPEN_LINEAGE,
        "blockers": blockers,
        "active_in_release": model.get("status") in SERVING_MODEL_STATUSES,
    }


def validate_open_release(rows: list[dict], lineages: list[dict]) -> list[str]:
    errors = [f"RESOURCE_NOT_VERIFIED_OPEN:{r['resource_id']}" for r in rows
              if r.get("active_in_release") and r.get("verification_status") != VERIFIED_OPEN_REUSE]
    errors += [f"MODEL_LINEAGE_NOT_OPEN:{m['model_id']}" for m in lineages
               if m.get("active_in_release") and m.get("lineage_status") != OPEN_LINEAGE]
    return errors


def _validate_release_components(root: Path, rights: list[dict]) -> list[str]:
    """Check the candidate's explicit resource inventory beyond model and dataset lineage."""
    from backend.app.services.resource_rights import operation_gate

    path = root / STRICT_RELEASE_MANIFEST
    if not path.is_file():
        return ["STRICT_OPEN_RELEASE_RESOURCE_MANIFEST_MISSING"]
    manifest = _load(path)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != "medtwin.strict-open-release.v1":
        return ["STRICT_OPEN_RELEASE_RESOURCE_MANIFEST_INVALID"]
    required = manifest.get("resources")
    if not isinstance(required, list) or not required or any(not isinstance(item, dict) for item in required):
        return ["STRICT_OPEN_RELEASE_RESOURCE_MANIFEST_INVALID"]
    ids = [item.get("resource_id") for item in required]
    if any(not isinstance(rid, str) or not rid for rid in ids) or len(ids) != len(set(ids)):
        return ["STRICT_OPEN_RELEASE_RESOURCE_MANIFEST_INVALID"]
    by_id = {resource["resource_id"]: resource for resource in rights}
    selected = [by_id[rid] for rid in ids if rid in by_id]
    types = {resource["resource_type"] for resource in selected}
    errors = [f"STRICT_OPEN_RESOURCE_TYPE_NOT_DECLARED:{kind}" for kind in sorted(
        {"code", "anatomy_asset", "weights", "annotations", "dataset"} - types
    )]
    for requirement in required:
        rid = requirement["resource_id"]
        resource = by_id.get(rid)
        if resource is None:
            errors.append(f"STRICT_OPEN_RESOURCE_NOT_IN_RIGHTS_REGISTRY:{rid}")
            continue
        assessment = assess_licence(resource.get("licence_spdx") or resource.get("licence_name"))
        if assessment.policy_class not in {OPEN_PERMISSIVE, OPEN_CONDITIONAL}:
            errors.append(f"STRICT_OPEN_RESOURCE_LICENCE_NOT_OPEN:{rid}")
        if resource.get("modification_allowed") is not True:
            errors.append(f"STRICT_OPEN_RESOURCE_MODIFICATION_BLOCKED:{rid}")
        for operation in ("commercial", "redistribution"):
            verdict = operation_gate([resource], [requirement], operation, root)
            if not verdict["allowed"]:
                errors.append(f"STRICT_OPEN_RESOURCE_{operation.upper()}_BLOCKED:{rid}")
    return errors


def _find_key(node: object, key: str) -> str | None:
    if isinstance(node, dict):
        if isinstance(node.get(key), str):
            return node[key]
        for value in node.values():
            found = _find_key(value, key)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = _find_key(item, key)
            if found:
                return found
    return None


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_audit(root: Path) -> dict:
    tasks = _load(root / "dataset_registry/tasks.json")["datasets"]
    models = _load(root / "model_registry/models.json")["models"]
    rights = _load(root / "rights_registry/resources.json")["resources"]
    evidence_path = root / EVIDENCE_MANIFEST
    evidence_entries = _load(evidence_path)["evidence"] if evidence_path.is_file() else []
    evidence_by_id = {entry["resource_id"]: entry for entry in evidence_entries}
    aliases = _load(root / ALIASES)
    leads_path = root / REPLACEMENT_LEADS
    leads = _load(leads_path)["datasets"] if leads_path.is_file() else {}
    weight_path = root / WEIGHT_EVIDENCE
    weight_evidence = _load(weight_path)["models"] if weight_path.is_file() else {}

    task_to_dataset = {task["task_id"]: d["id"] for d in tasks for task in d.get("tasks") or []}
    licence_by_dataset = {d["id"]: (d.get("license") or {}).get("name") or "" for d in tasks}
    used: dict[str, list[str]] = {}
    for model in models:
        bundle = model.get("artifact_bundle") or {}
        dataset, _ = resolve_dataset(_manifest_task(bundle.get("split_manifest_path")), model["model_id"],
                                     bundle.get("dataset_license"), task_to_dataset, aliases, licence_by_dataset)
        if dataset:
            used.setdefault(dataset, []).append(model["model_id"])

    rows = [dataset_row(d, evidence_by_id=evidence_by_id, root=root, used_by_models=tuple(used.get(d["id"], ()))) for d in tasks]
    status = {row["resource_id"]: row["verification_status"] for row in rows}
    candidates = {}
    owners: dict[str, set[str]] = {}
    for dataset in tasks:
        rid = dataset["id"]
        evidence = evidence_by_id.get(rid, {})
        identifiers = {dataset.get("source_sha256")}
        for value in (evidence.get("evidence_url"), dataset.get("source_archive"), (dataset.get("license") or {}).get("source")):
            if isinstance(value, str) and value.startswith("https://") and not any(char.isspace() for char in value):
                identifiers.add(value)
        candidates[rid] = identifiers - {None, ""}
        for reference in candidates[rid]:
            owners.setdefault(reference, set()).add(rid)
    verified_weight_sources = {
        d["id"]: {"sha256": d.get("source_sha256"),
                  "references": {ref for ref in candidates[d["id"]] if len(owners[ref]) == 1}}
        for d in tasks if status[d["id"]] == VERIFIED_OPEN_REUSE
    }
    lineages = [model_lineage(m, task_to_dataset, status, aliases=aliases, licence_by_dataset=licence_by_dataset,
                              weight_evidence=weight_evidence.get(m["model_id"]), root=root,
                              verified_weight_sources=verified_weight_sources) for m in models]
    active_datasets = {d for lineage in lineages if lineage["active_in_release"] for d in lineage["training_datasets"]}
    for row in rows:
        row["active_in_release"] = row["resource_id"] in active_datasets

    protocols = []
    for path in sorted((root / "docs/validation/protocols").glob("*-v9.json")):
        protocol = _load(path)
        task = _find_key(protocol, "task_id")
        data = protocol.get("data") if isinstance(protocol.get("data"), dict) else {}
        folder = _manifest_task(data.get("manifest_path")) or task
        dataset_id, alias_blockers = resolve_dataset(folder, None, data.get("licence"), task_to_dataset, aliases, licence_by_dataset)
        dataset_status = status.get(dataset_id or "", "DATASET_UNRESOLVED")
        protocols.append({
            "protocol": path.stem,
            "task_id": task or "",
            "dataset_id": dataset_id or "",
            "runs_approved": protocol.get("runs_approved") is True,
            "dataset_status": alias_blockers[0] if alias_blockers else dataset_status,
        })

    other: dict[str, dict[str, int]] = {}
    for record in rights:
        if record["resource_type"] == "dataset":
            continue
        assessment = assess_licence(record.get("licence_spdx") or record.get("licence_name"))
        bucket = other.setdefault(record["resource_type"], {})
        key = assessment.policy_class if (record.get("licence_spdx") or record.get("licence_name")) else "LICENCE_NOT_RECORDED"
        bucket[key] = bucket.get(key, 0) + 1

    return {
        "policy_version": POLICY_VERSION,
        "inputs": {
            name.as_posix(): hashlib.sha256((root / name).read_text(encoding="utf-8").encode("utf-8")).hexdigest()
            for name in (Path("dataset_registry/tasks.json"), Path("model_registry/models.json"),
                         Path("rights_registry/resources.json"), EVIDENCE_MANIFEST, ALIASES, WEIGHT_EVIDENCE, REPLACEMENT_LEADS,
                         STRICT_RELEASE_MANIFEST)
            if (root / name).is_file()
        },
        "datasets": rows,
        "models": lineages,
        "protocols": protocols,
        "replacement_leads": leads,
        "rights_registry_other": other,
        "evidence_entries": len(evidence_entries),
        "release_errors": validate_open_release(rows, lineages) + _validate_release_components(root, rights),
    }


def resource_verdict(audit: dict, target: str) -> list[str]:
    """Recheck a named task even after it drops off the release error list."""
    if target == "release-components":
        return [error for error in audit["release_errors"] if error.startswith("STRICT_OPEN_")]
    kind, _, resource_id = target.partition(":")
    if kind == "model":
        row = next((m for m in audit["models"] if m["model_id"] == resource_id), None)
    elif kind == "dataset":
        row = next((d for d in audit["datasets"] if d["resource_id"] == resource_id), None)
    else:
        row = None
    if row is None:
        return ["UNKNOWN_AUDIT_RESOURCE"]
    return list(row["blockers"])


def release_task_csv(audit: dict) -> str:
    datasets = {row["resource_id"]: row for row in audit["datasets"]}
    models = {row["model_id"]: row for row in audit["models"]}
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["finding", "resource", "affected_datasets", "affected_models", "organ", "task",
                     "original_restriction", "required_evidence", "replacement_candidate",
                     "implementation_action", "verification_test", "status"])
    for finding in audit["release_errors"]:
        category, _, rid = finding.partition(":")
        if category == "MODEL_LINEAGE_NOT_OPEN":
            row = models[rid]
            linked = row["training_datasets"]
            model_ids, organ, task = [rid], row["organ"], row["task"]
            target, reasons = f"model:{rid}", row["blockers"]
            evidence = "Bind the exact output checkpoint, dataset version and initialization to the original training record."
            candidate = "Evaluate fresh initialization on verified task-matched data under a new protocol."
            if row["processor_only"]:
                evidence = "Disambiguate processor code, optional learned components and their complete release dependency rights."
                candidate = "Verify the processor implementation and each bundled dependency."
            elif not linked:
                evidence += " Identify every upstream corpus, weight and its publisher terms."
                candidate = "No verified replacement weights for the registered task."
            action = f"Trace the {row['framework']} implementation and recover the original provenance."
        elif category == "RESOURCE_NOT_VERIFIED_OPEN":
            row = datasets[rid]
            linked = [rid]
            model_ids, organ = row["used_by_models"], row["system"]
            task = " | ".join(row["task_targets"]) or row["modality"]
            target, reasons = f"dataset:{rid}", row["blockers"]
            evidence = row["recorded_licence"] or "Original publisher terms missing"
            evidence = f"Verify permission for commercial use, modification and redistribution of the exact data and labels. Recorded terms: {evidence}"
            candidate = "No task-compatible open replacement verified."
            action = "Obtain exact publisher terms and compare annotation scope, grouping and evaluation eligibility."
        else:
            target, reasons = "release-components", [finding]
            linked, model_ids, organ, task = [], [], "All declared release components", "Release packaging"
            evidence = "Hash-bound complete component inventory, matching rights evidence and operation permissions."
            candidate = "Review the exact candidate inventory."
            action = "Reconcile shipped code, weights, anatomical assets, datasets and annotations with reviewed rights records."
        for dataset_id in linked:
            if datasets[dataset_id]["verification_status"] == VERIFIED_OPEN_REUSE:
                continue
            lead = audit["replacement_leads"].get(dataset_id, {})
            if lead:
                candidate += f" Data lead for {dataset_id}: {lead['candidate']}. {lead['annotation_fit']}"
                action += " " + lead["integration"]
            elif category == "MODEL_LINEAGE_NOT_OPEN":
                candidate += f" No verified replacement data for {dataset_id}."
        writer.writerow([finding, rid or "release-components", " | ".join(linked), " | ".join(model_ids),
                         organ, task, " | ".join(reasons), evidence, candidate, action,
                         f"python -m scripts.open_resource_audit verify-resource --resource {target}", "BLOCKED"])
    return output.getvalue()


def _count(items: list[dict], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        counts[item[key]] = counts.get(item[key], 0) + 1
    return dict(sorted(counts.items()))


def _md_table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in row) + " |" for row in rows]
    return "\n".join(out) + "\n"


_NOTICE = ("Generated by `python -m scripts.open_resource_audit write` from the dataset, model and rights registries and "
           "the licence evidence manifest. It applies the owner's strict open-resource policy (11 December 2026). "
           "It is an engineering gate, not legal advice; an owner authorisation never makes a resource open.\n")


def render_reports(audit: dict) -> dict[str, str]:
    datasets, models, protocols = audit["datasets"], audit["models"], audit["protocols"]
    status_counts = _count(datasets, "verification_status")
    class_counts = _count(datasets, "policy_class")
    lineage_counts = _count(models, "lineage_status")
    active_models = [m for m in models if m["active_in_release"]]
    reports: dict[str, str] = {"MEDTWIN_OPEN_RELEASE_TASKS.csv": release_task_csv(audit)}

    inventory = ["# MedTwin existing resource inventory\n", _NOTICE,
                 f"Policy `{audit['policy_version']}`. Input SHA-256: " +
                 ", ".join(f"`{k}` {v[:12]}" for k, v in audit["inputs"].items()) + ".\n",
                 "## Datasets\n",
                 f"{len(datasets)} registered datasets. Hash-bound licence evidence entries: {audit['evidence_entries']}.\n",
                 _md_table(["Licence class", "Datasets"], [[k, str(v)] for k, v in class_counts.items()]),
                 _md_table(["Verification status", "Datasets"], [[k, str(v)] for k, v in status_counts.items()]),
                 "## Models\n",
                 f"{len(models)} registered models, {len(active_models)} served ("
                 + ", ".join(f"`{state}`" for state in sorted({m["registry_status"] for m in active_models})) + ").\n",
                 _md_table(["Lineage status", "Models"], [[k, str(v)] for k, v in lineage_counts.items()]),
                 "## Other rights-registry records\n",
                 "Code, weights, annotation and anatomy-asset records in `rights_registry/resources.json`, by recorded licence class.\n",
                 _md_table(["Type", "Class", "Records"],
                           [[t, c, str(n)] for t, buckets in sorted(audit["rights_registry_other"].items()) for c, n in sorted(buckets.items())]),
                 "## Strict open release\n",
                 (f"Release check: **{len(audit['release_errors'])} blocking findings**; the active release is not yet open-only.\n"
                  if audit["release_errors"] else "Release check: no blocking findings.\n")]
    reports["MEDTWIN_EXISTING_RESOURCE_INVENTORY.md"] = "\n".join(inventory)

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["resource_id", "resource_type", "resource_name", "modality", "system", "recorded_licence", "licence_spdx",
                     "policy_class", "verification_status", "in_use", "active_in_release", "used_by_models", "blockers", "upstream_url"])
    for row in datasets:
        writer.writerow([row["resource_id"], row["resource_type"], row["resource_name"], row["modality"], row["system"],
                         row["recorded_licence"], row["licence_spdx"], row["policy_class"], row["verification_status"],
                         str(row["in_use"]).lower(), str(row["active_in_release"]).lower(), ";".join(row["used_by_models"]),
                         ";".join(row["blockers"]), row["upstream_url"]])
    reports["MEDTWIN_RESOURCE_REUSE_MATRIX.csv"] = buffer.getvalue()

    replacement = io.StringIO()
    writer = csv.writer(replacement, lineterminator="\n")
    writer.writerow(["resource_id", "system", "modality", "task_targets", "model_ids", "blockers", "candidate",
                     "publisher_licence", "publisher_url", "annotation_compatibility", "local_availability",
                     "required_storage", "integration_requirements", "retraining_requirements", "evaluation_requirements"])
    for row in datasets:
        lead = audit["replacement_leads"].get(row["resource_id"], {})
        verified = row["verification_status"] == VERIFIED_OPEN_REUSE
        writer.writerow([row["resource_id"], row["system"], row["modality"], ";".join(row["task_targets"]),
                         ";".join(row["used_by_models"]), ";".join(row["blockers"]),
                         lead.get("candidate", "Reuse registered source" if verified else "No task-compatible open replacement verified"),
                         lead.get("licence", row["licence_spdx"] if verified else ""),
                         lead.get("url", row["upstream_url"]), lead.get("annotation_fit", "Scope review required"),
                         lead.get("local_availability", "See the local readiness and storage inventory"),
                         lead.get("storage", "Verify registered payload before reserving additional capacity"),
                         lead.get("integration", "Bind exact version, privacy review and task-specific adapter evidence"),
                         "Requires verified rights, exact lineage and an approved experiment protocol",
                         "Register patient/site separation, task metrics and independent evaluation before qualification"])
    reports["MEDTWIN_RESOURCE_REPLACEMENT_MATRIX.csv"] = replacement.getvalue()

    quarantined = [r for r in datasets if r["verification_status"] == QUARANTINE_RESTRICTED]
    quarantine = ["# MedTwin quarantined resources\n", _NOTICE,
                  ("Quarantine excludes a resource from the strict open release. It deletes nothing and does not, by itself, stop "
                   "development training the owner approved; source data, checkpoints and results are preserved for audit.\n"),
                  (f"{len(quarantined)} datasets are quarantined: their recorded terms are restrictive, or they are in use and their "
                   "licence is unknown.\n"),
                  _md_table(["Dataset", "Recorded terms", "Reasons", "Used by models", "Training-eligible tasks"],
                            [[r["resource_id"], r["recorded_licence"][:120], ", ".join(r["blockers"]), ", ".join(r["used_by_models"]) or "-",
                              ", ".join(r["training_eligible_tasks"]) or "-"] for r in quarantined]),
                  "## V9 protocols whose dataset is quarantined\n",
                  _md_table(["Protocol", "Dataset", "Runs approved"],
                            [[p["protocol"], p["dataset_id"], "yes" if p["runs_approved"] else "no"]
                             for p in protocols if p["dataset_status"] == QUARANTINE_RESTRICTED])]
    reports["MEDTWIN_QUARANTINED_RESOURCES.md"] = "\n".join(quarantine)

    lineage = ["# MedTwin training lineage audit\n", _NOTICE,
               ("A model enters the strict open release only when every training dataset is `VERIFIED_OPEN_REUSE` and its starting "
                "weights have recorded open terms. ImageNet, COCO and Kinetics initializations require evidence for the exact "
                "artifact, licence, redistribution terms and training-data lineage. Unrecorded starting weights fail closed.\n"),
               _md_table(["Model", "Registry status", "Training datasets", "Lineage", "Blockers"],
                         [[m["model_id"], m["registry_status"], ", ".join(m["training_datasets"]) or "-", m["lineage_status"],
                           ", ".join(m["blockers"]) or "-"] for m in models]),
               "## V9 protocol runs\n",
               _md_table(["Protocol", "Task", "Dataset", "Dataset status", "Runs approved"],
                         [[p["protocol"], p["task_id"], p["dataset_id"] or "-", p["dataset_status"], "yes" if p["runs_approved"] else "no"]
                          for p in protocols])]
    reports["MEDTWIN_TRAINING_LINEAGE_AUDIT.md"] = "\n".join(lineage)

    evidence = {
        "policy_version": audit["policy_version"],
        "notice": "Status of hash-bound licence evidence per dataset. Evidence snapshots live in rights_registry/licence_evidence/.",
        "datasets": [{"resource_id": r["resource_id"], "licence_spdx": r["licence_spdx"] or None, "policy_class": r["policy_class"],
                      "verification_status": r["verification_status"], "blockers": r["blockers"],
                      "verification_dimensions": r["verification_dimensions"]} for r in datasets],
    }
    reports["MEDTWIN_LICENCE_EVIDENCE_MANIFEST.json"] = json.dumps(evidence, indent=1, ensure_ascii=False) + "\n"
    return reports


EVIDENCE_DIR = Path("rights_registry/licence_evidence")
_USER_AGENT = "medtwin-licence-audit/1.0 (research software; licence verification)"


def record_evidence(root: Path, resource_id: str, data: bytes, *, source: str, spdx: str, kind: str, retrieved_on: str,
                    obligations: dict | None = None, extra: dict | None = None, document_format: str = "json",
                    publisher: str | None = None, resource_version: str | None = None,
                    licence_text: str | None = None) -> dict:
    """Store one evidence snapshot (never overwriting) and upsert its manifest entry. Returns the entry."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", resource_id):
        raise ValueError("resource_id must be a registry id")
    if document_format not in _EVIDENCE_EXTENSIONS:
        raise ValueError("unsupported evidence document format")
    if date.fromisoformat(retrieved_on).isoformat() != retrieved_on:
        raise ValueError("retrieval date must be ISO YYYY-MM-DD")
    if len(data) > 4 * 1024**2:
        raise ValueError("evidence larger than 4 MiB")
    stated = _document_licences(data, document_format, licence_text)
    if stated != {spdx}:
        raise ValueError(f"evidence states {sorted(stated)}, expected only {spdx}")
    stem = re.sub(r"[^a-z0-9]+", "-", re.sub(r"^https?://", "", source.lower())).strip("-")[:60]
    relative = EVIDENCE_DIR / resource_id / f"{retrieved_on}-{stem}{_EVIDENCE_EXTENSIONS[document_format]}"
    entry: dict[str, Any] = {"resource_id": resource_id, "licence_spdx": spdx, "evidence_kind": kind, "evidence_url": source,
             "evidence_path": relative.as_posix(), "evidence_sha256": hashlib.sha256(data).hexdigest(), "retrieved_on": retrieved_on}
    if obligations:
        entry["obligations"] = obligations
    if document_format != "json" or any(value is not None for value in (publisher, resource_version, licence_text)):
        entry.update(document_format=document_format, publisher=publisher, resource_version=resource_version,
                     licence_text=licence_text)
        if not _publisher_metadata_complete(entry):
            raise ValueError("publisher, exact resource version, HTTPS source and exact licence text are required")
    reserved = entry.keys() | {"document_format", "publisher", "resource_version", "licence_text", "superseded_evidence"}
    if (extra or {}).keys() & reserved:
        raise ValueError("extra metadata cannot override the verified evidence fields")
    entry.update(extra or {})
    target = root / relative
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("evidence path must stay within the repository")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as handle:
        handle.write(data)
    manifest_path = root / EVIDENCE_MANIFEST
    manifest = _load(manifest_path) if manifest_path.is_file() else {
        "schema_version": "medtwin.open-licence-evidence.v1",
        "notice": "Hash-bound publisher licence evidence for scripts/open_resource_audit.py. Snapshots are never overwritten.",
        "evidence": []}
    previous = [e for e in manifest["evidence"] if e["resource_id"] == resource_id]
    if previous:
        entry["superseded_evidence"] = [p["evidence_path"] for p in previous if p.get("evidence_path")] + \
            [s for p in previous for s in p.get("superseded_evidence", [])]
    manifest["evidence"] = sorted([e for e in manifest["evidence"] if e["resource_id"] != resource_id] + [entry],
                                  key=lambda e: e["resource_id"])
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return entry


WEIGHT_LINEAGE_DIR = Path("rights_registry/weight_lineage")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# What a trainer review looks at. A named source of weights trained elsewhere, a `weights=` argument, code that cannot be
# read statically and an imported name with a second meaning always refuse the record. A variable called `weights` (also
# how class-weight vectors are written), every reference to something that reads bytes or writes a tensor in place, under
# whatever name it was imported, and a name looked up at run time refuse it until the reviewer acknowledges that exact
# file:line; the code stays in the record.
NAMED_EXTERNAL_WEIGHTS = re.compile(
    r"pretrained|hub\.load|load_url|model_zoo|load_coco_initialization|imagenet|(?-i:\b[A-Z]\w*_Weights\b)", re.IGNORECASE)
LOADERS = {"load", "loads", "load_state_dict", "load_weights", "load_file", "load_model", "Unpickler", "open", "safe_open",
           "read_bytes", "fromfile", "from_file", "frombuffer", "memmap", "File", "loadtxt", "genfromtxt", "urlopen", "urlretrieve",
           "copy_", "set_", "data", "setattr", "vars", "__dict__"}
DYNAMIC_MODULES = {"importlib", "runpy", "builtins", "__builtins__"}
DYNAMIC_BUILTINS = {"exec", "eval", "compile", "__import__", "globals"}
PACKAGE_VERSION = "importlib.metadata.version"  # the one harmless importlib name; it returns a string
DYNAMIC_LOOKUPS = {"attrgetter", "methodcaller", "__getattribute__", "__builtins__"}


def _import_names(path: str, tree: ast.AST) -> dict[str, str]:
    """Local name -> the dotted name it was imported from. Scopes are not followed, so a file that imports two things under
    one name is refused, and so is one that rebinds a json import: json reads are exempt from acknowledgement, whereas any
    other rebound name still shows up where the loader itself is referenced."""
    names: dict[str, str] = {}
    bound = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if isinstance(node, ast.ImportFrom):
                    name, target = alias.asname or alias.name, f"{'.' * node.level}{node.module or ''}.{alias.name}"
                else:
                    name = alias.asname or alias.name.split(".")[0]
                    target = alias.name if alias.asname else name
                if names.setdefault(name, target) != target:
                    raise ValueError(f"TRAINER_NAME_HAS_TWO_MEANINGS:{path}:{name}")
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound.add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            bound.add(node.name)
        elif isinstance(node, ast.MatchMapping):
            bound.add(node.rest)
    if rebound := {name for name in bound & names.keys() if names[name].partition(".")[0] == "json"}:
        raise ValueError(f"TRAINER_NAME_HAS_TWO_MEANINGS:{path}:{min(rebound)}")
    return names


def _dotted(node: ast.AST, names: dict[str, str]) -> str:
    """`t.load` after `import torch as t` is torch.load; an owner that is not a plain name becomes `?`."""
    if isinstance(node, ast.Name):
        return names.get(node.id, node.id)
    return f"{_dotted(node.value, names)}.{node.attr}" if isinstance(node, ast.Attribute) else "?"


def _review_source(path: str, source: str) -> tuple[dict[int, str], list[ast.AST]]:
    """Lines the reviewer must acknowledge, and the import statements. Refuses external weights and dynamic code."""
    text = source.splitlines()
    for number, line in enumerate(text, start=1):
        if NAMED_EXTERNAL_WEIGHTS.search(line):
            raise ValueError(f"TRAINER_HAS_EXTERNAL_WEIGHT_PATH:{path}:{number}")
    tree = ast.parse(source)
    names, lines, imports = _import_names(path, tree), set(), []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(node)
            modules = [node.module or ""] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names]
            versions_only = isinstance(node, ast.ImportFrom) and all(f"{node.module}.{alias.name}" == PACKAGE_VERSION for alias in node.names)
            if not versions_only and (any(name.split(".")[0] in DYNAMIC_MODULES for name in modules) or any(
                    alias.name == "*" or alias.name in DYNAMIC_LOOKUPS for alias in node.names)):
                raise ValueError(f"TRAINER_HAS_DYNAMIC_CODE:{path}:{node.lineno}")
        elif isinstance(node, (ast.Name, ast.Attribute)):
            dotted = _dotted(node, names)
            root, last = dotted.partition(".")[0], dotted.rpartition(".")[2]
            if root in DYNAMIC_MODULES and dotted != PACKAGE_VERSION or dotted in DYNAMIC_BUILTINS or last in DYNAMIC_LOOKUPS:
                raise ValueError(f"TRAINER_HAS_DYNAMIC_CODE:{path}:{node.lineno}")
            plain_variable = isinstance(node, ast.Name) and (node.id == "data" or not isinstance(node.ctx, ast.Load))
            if last in LOADERS and root != "json" and not plain_variable:
                lines.add(node.lineno)
        elif isinstance(node, ast.Dict) and any(isinstance(key, ast.Constant) and key.value == "weights" for key in node.keys):
            raise ValueError(f"TRAINER_HAS_EXTERNAL_WEIGHT_PATH:{path}:{node.lineno}")
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            empty = isinstance(node.value, ast.Constant) and node.value.value is None
            if not empty and any(isinstance(name, ast.Name) and name.id == "weights" for target in targets for name in ast.walk(target)):
                lines.add(node.lineno)
        elif isinstance(node, ast.Call):
            if any(keyword.arg in {"weights", "weights_backbone"}
                   and not (isinstance(keyword.value, ast.Constant) and keyword.value.value is None) for keyword in node.keywords):
                raise ValueError(f"TRAINER_HAS_EXTERNAL_WEIGHT_PATH:{path}:{node.lineno}")
            if _dotted(node.func, names) == "getattr":
                looked_up = node.args[1] if len(node.args) > 1 else None
                attribute = looked_up.value if isinstance(looked_up, ast.Constant) else None
                if attribute in DYNAMIC_BUILTINS | DYNAMIC_LOOKUPS:
                    raise ValueError(f"TRAINER_HAS_DYNAMIC_CODE:{path}:{node.lineno}")
                if attribute is None or attribute in LOADERS:
                    lines.add(node.lineno)
    return {number: text[number - 1].strip() for number in lines}, imports


def _run_was_resumed(config: dict, run_dir: Path) -> bool | None:
    """What the run's own record says; None when it says nothing. Any sign of a resume outweighs a statement."""
    statements: list[bool] = []

    def visit(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in {"resumed_from_epoch", "resumed_after_epoch"}:
                    statements.append(value is not None)
                elif key == "resumed":
                    statements.append(value is not False)
                else:
                    visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(config)
    log = run_dir / "log.jsonl"
    if log.is_file() and re.search(r'"resumed(?:_from_epoch|_after_epoch)?"(?!\s*:\s*(?:null|false))',
                                   log.read_text(encoding="utf-8", errors="replace")):
        statements.append(True)
    return any(statements) if statements else None


def _repository_imports(path: str, imports: list[ast.AST], tracked: set[str]) -> set[str]:
    """Repository files behind the import statements of one file (`app.*` lives under backend/)."""
    found = set()
    package = Path(path).parent.parts
    for node in imports:
        if isinstance(node, ast.Import):
            modules = [tuple(alias.name.split(".")) for alias in node.names]
        else:
            base = package[:len(package) - node.level + 1] if node.level else ()
            module = base + tuple((node.module or "").split(".") if node.module else ())
            modules = [module, *(module + (alias.name,) for alias in node.names)]
        for module in modules:
            for prefix in ((), ("backend",)):
                stem = "/".join(prefix + module)
                found.update(name for name in (f"{stem}.py", f"{stem}/__init__.py") if name in tracked)
    return found


def _trainer_review(root: Path, commit: str, trainer_files: list[str],
                    acknowledged_lines: list[str] | None = None) -> tuple[dict, list[dict]]:
    import subprocess

    def git(*arguments: str) -> bytes:
        return subprocess.run(["git", *arguments], cwd=root, capture_output=True, check=True).stdout

    pending = set(acknowledged_lines or [])
    hashes, acknowledged, imported = {}, [], set()
    try:
        tracked = set(git("ls-tree", "-r", "--name-only", "-z", commit).decode("utf-8").split("\0"))
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"TRAINING_COMMIT_UNAVAILABLE:{commit}") from exc
    for path in trainer_files:
        if path not in tracked:
            raise ValueError(f"TRAINER_NOT_AT_COMMIT:{path}")
        data = git("show", f"{commit}:{path}")
        hashes[path] = hashlib.sha256(data).hexdigest()
        lines, imports = _review_source(path, data.decode("utf-8"))
        for number, code in sorted(lines.items()):
            where = f"{path}:{number}"
            if where not in pending:
                raise ValueError(f"TRAINER_LINE_NOT_ACKNOWLEDGED:{where}")
            pending.discard(where)
            acknowledged.append({"file": path, "line": number, "code": code})
        imported |= _repository_imports(path, imports, tracked)
    if pending:
        raise ValueError(f"ACKNOWLEDGED_LINE_NEEDS_NO_REVIEW:{min(pending)}")
    for path in sorted(imported - set(trainer_files)):
        if git("show", f"{commit}:{path}").strip():  # an empty package marker has nothing to review
            raise ValueError(f"TRAINER_DEPENDENCY_NOT_REVIEWED:{path}")
    return hashes, acknowledged


def record_from_scratch(root: Path, model_id: str, *, reviewed_on: str, reproduction_receipt: str | None = None,
                        trainer_files: list[str] | None = None, review_note: str | None = None,
                        acknowledged_lines: list[str] | None = None) -> dict:
    """Write a hash-bound FROM_SCRATCH training record for the registered checkpoint of one model.

    Basis CHECKPOINT_REPRODUCED_FROM_REGISTERED_DATA: a receipt shows that the named code, starting from new parameters,
    rebuilt this exact checkpoint from the registered data (scripts/reproduce_checkpoint_lineage.py). It is the strongest
    basis and the only one for a resumed run or a run from a modified working tree.
    Basis TRAINER_CODE_AT_CLEAN_COMMIT: a run that started from a clean commit and was never resumed. The named trainer
    files must cover every repository import, contain no external-weight path or dynamic code, and have each weight load
    acknowledged by line. This is a reviewer's reading of the code, not a proof.
    Anything else is refused, and the registered checkpoint must still match its SHA-256.
    """
    date.fromisoformat(reviewed_on)
    models = {m["model_id"]: m for m in _load(root / "model_registry/models.json")["models"]}
    model = models.get(model_id)
    if model is None:
        raise ValueError(f"MODEL_NOT_REGISTERED:{model_id}")
    framework = str(model.get("framework") or "")
    if reproduction_receipt is None and not (trainer_files and review_note and review_note.strip()):
        raise ValueError(f"FROM_SCRATCH_BASIS_REQUIRED:{framework}")
    if reproduction_receipt is not None and (trainer_files or acknowledged_lines):
        raise ValueError("CHOOSE_ONE_FROM_SCRATCH_BASIS")
    bundle = model.get("artifact_bundle") or {}
    checkpoint_sha = str(bundle.get("checkpoint_sha256") or "")
    if not SHA256.fullmatch(checkpoint_sha) or not bundle.get("dataset_version") or not bundle.get("checkpoint_path"):
        raise ValueError("REGISTERED_CHECKPOINT_IDENTITY_INCOMPLETE")
    checkpoint = (root / bundle["checkpoint_path"]).resolve()
    if not checkpoint.is_relative_to(root.resolve()) or not checkpoint.is_file():
        raise ValueError("REGISTERED_CHECKPOINT_MISSING")
    if _sha256_file(checkpoint) != checkpoint_sha:
        raise ValueError("REGISTERED_CHECKPOINT_HASH_MISMATCH")
    config_path = next((checkpoint.parent / name for name in ("config.json", "execution.json")
                        if (checkpoint.parent / name).is_file()), checkpoint.parent / "config.json")
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    if config.get("model_id") != model_id:
        raise ValueError("RUN_CONFIG_IS_FOR_ANOTHER_MODEL")
    git = config.get("git") or {}
    if reproduction_receipt is not None:
        raw, receipt = _read_reproduction(root, reproduction_receipt)
        if not _reproduction_verified(receipt, model):
            raise ValueError("REPRODUCTION_NOT_VERIFIED")
        basis = {"basis": REPRODUCED_BASIS,
                 "reproduction": {"path": Path(reproduction_receipt).as_posix(), "sha256": hashlib.sha256(raw).hexdigest()}}
    else:
        commit = str(git.get("commit") or "")
        if git.get("working_tree_clean") is not True or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("TRAINING_CODE_NOT_AT_A_CLEAN_COMMIT")
        resumed = _run_was_resumed(config, checkpoint.parent)
        if resumed is None:  # older trainers write the field only when they resume: silence is not evidence
            raise ValueError("RESUME_STATUS_NOT_RECORDED")
        if resumed:
            raise ValueError("RESUMED_RUN_NEEDS_A_REPLAY")
        hashes, acknowledged = _trainer_review(root, commit, list(trainer_files or []), acknowledged_lines)
        basis = {"basis": TRAINER_REVIEW_BASIS, "trainer_files_sha256": hashes, "lines_acknowledged": acknowledged,
                 "review_note": str(review_note).strip()}
    record = {
        "schema": "medtwin.weight-lineage-record.v2",
        "model_id": model_id,
        "checkpoint_sha256": checkpoint_sha,
        "dataset_version": bundle["dataset_version"],
        "initialization": "FROM_SCRATCH",
        "starting_weights": [],
        **basis,
        "framework": framework,
        "checkpoint_verified_on": reviewed_on,
        "run": {
            "folder": checkpoint.parent.name,
            "record_file": config_path.name,
            "record_sha256": hashlib.sha256(config_bytes).hexdigest(),
            "git_commit": git.get("commit"),
            "working_tree_clean": git.get("working_tree_clean"),
            "resumed": _run_was_resumed(config, checkpoint.parent),
        },
    }
    target = root / WEIGHT_LINEAGE_DIR / f"{model_id}-{reviewed_on}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(record, indent=1) + "\n").encode("utf-8")
    with target.open("xb") as handle:
        handle.write(payload)
    evidence_path = root / WEIGHT_EVIDENCE
    evidence = _load(evidence_path) if evidence_path.is_file() else {
        "schema_version": "medtwin.open-weight-evidence.v1",
        "notice": "Starting-weight lineage per registered model for scripts/open_resource_audit.py.",
        "models": {}}
    previous = evidence["models"].get(model_id) or {}
    superseded = [*previous.get("superseded_records", []),
                  *([previous["training_record_path"]] if previous.get("training_record_path") else [])]
    evidence["models"][model_id] = {
        "initialization": "FROM_SCRATCH", "artifacts": [],
        "training_record_path": (WEIGHT_LINEAGE_DIR / target.name).as_posix(),
        "training_record_sha256": hashlib.sha256(payload).hexdigest(),
        **({"superseded_records": superseded} if superseded else {}),
    }
    evidence["models"] = dict(sorted(evidence["models"].items()))
    evidence_path.write_text(json.dumps(evidence, indent=1) + "\n", encoding="utf-8", newline="\n")
    return record


def _fetch(url: str, accept: str) -> bytes:
    import urllib.request

    if not url.startswith("https://"):
        raise ValueError("evidence must come from an https publisher endpoint")
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(request, timeout=60) as response:
        if urlsplit(response.geturl()).scheme != "https":
            raise ValueError("publisher evidence redirected outside HTTPS")
        data = response.read(4 * 1024**2 + 1)
    if len(data) > 4 * 1024**2:
        raise ValueError("evidence larger than 4 MiB")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Strict open-resource audit for MedTwin.")
    parser.add_argument("command", choices=("write", "check", "validate-release", "verify-resource", "fetch-evidence", "copy-evidence",
                                            "record-from-scratch"))
    parser.add_argument("--model", help="registered model id (record-from-scratch)")
    parser.add_argument("--reviewed-on", help="ISO date of the checkpoint and lineage review (record-from-scratch)")
    parser.add_argument("--reproduction", help="repository path of a checkpoint reproduction receipt (record-from-scratch)")
    parser.add_argument("--trainer", action="append", default=[],
                        help="repository path of a file that built or trained the network (record-from-scratch, repeatable)")
    parser.add_argument("--review-note", help="why every listed weight load reads the run's own state (record-from-scratch)")
    parser.add_argument("--acknowledge", action="append", default=[], metavar="FILE:LINE",
                        help="a state load or `weights = ...` line the reviewer read and found to be the run's own "
                             "(record-from-scratch, repeatable)")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--resource")
    parser.add_argument("--source", help="https publisher API URL (fetch-evidence) or local publisher file (copy-evidence)")
    parser.add_argument("--spdx")
    parser.add_argument("--accept", default="application/json")
    parser.add_argument("--retrieved-on")
    parser.add_argument("--attribution")
    parser.add_argument("--share-alike")
    parser.add_argument("--document-format", choices=_EVIDENCE_EXTENSIONS, default="json")
    parser.add_argument("--publisher")
    parser.add_argument("--resource-version")
    parser.add_argument("--licence-text", help="Exact licensing statement from the publisher document")
    parser.add_argument("--publisher-url", help="Official source URL for a locally saved publisher document")
    args = parser.parse_args(argv)
    if args.command == "record-from-scratch":
        if not (args.model and args.reviewed_on):
            parser.error("--model and --reviewed-on are required")
        print(json.dumps(record_from_scratch(args.root, args.model, reviewed_on=args.reviewed_on,
                                             reproduction_receipt=args.reproduction, trainer_files=args.trainer or None, review_note=args.review_note,
                                             acknowledged_lines=args.acknowledge or None), indent=1))
        return 0
    if args.command in {"fetch-evidence", "copy-evidence"}:
        if not (args.resource and args.source and args.spdx and args.retrieved_on):
            parser.error("--resource, --source, --spdx and --retrieved-on are required")
        obligations = {k: v for k, v in (("attribution", args.attribution), ("share_alike", args.share_alike)) if v}
        if args.command == "fetch-evidence":
            data, kind, extra = _fetch(args.source, args.accept), "publisher_document", {}
            source = args.source
        else:
            source_path = Path(args.source)
            data = source_path.read_bytes()
            source = args.publisher_url or f"local publisher file {source_path.name}"
            kind = "publisher_document" if args.publisher_url else "in_archive"
            extra = {} if args.publisher_url else {
                "archive_file_sha256": hashlib.sha256(data).hexdigest(), "archive_authenticity_verified": False,
            }
        entry = record_evidence(args.root, args.resource, data, source=source, spdx=args.spdx, kind=kind,
                                retrieved_on=args.retrieved_on, obligations=obligations or None, extra=extra,
                                document_format=args.document_format, publisher=args.publisher,
                                resource_version=args.resource_version, licence_text=args.licence_text)
        print(json.dumps(entry, indent=1))
        return 0
    audit = build_audit(args.root)
    if args.command == "verify-resource":
        if not args.resource:
            parser.error("--resource must identify a model:<id>, dataset:<id> or release-components")
        blockers = resource_verdict(audit, args.resource)
        print(json.dumps({"resource": args.resource, "blockers": blockers}, sort_keys=True))
        return 1 if blockers else 0
    reports = render_reports(audit)
    target = args.root / REPORT_DIR
    if args.command == "write":
        target.mkdir(parents=True, exist_ok=True)
        for name, content in reports.items():
            (target / name).write_text(content, encoding="utf-8", newline="\n")
        print(f"wrote {len(reports)} reports to {REPORT_DIR.as_posix()}")
        return 0
    if args.command == "check":
        stale = [name for name, content in reports.items()
                 if not (target / name).is_file() or (target / name).read_text(encoding="utf-8") != content]
        for name in stale:
            print(f"STALE {REPORT_DIR.as_posix()}/{name}")
        return 1 if stale else 0
    for error in audit["release_errors"]:
        print(error)
    print(f"{len(audit['release_errors'])} blocking findings for the strict open release")
    return 1 if audit["release_errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
