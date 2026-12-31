"""Strict open-resource policy: licence classification, fail-closed status and release validation."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from scripts import open_resource_audit as ora


@pytest.mark.parametrize(
    ("text", "spdx", "policy_class"),
    [
        ("CC BY 4.0", "CC-BY-4.0", ora.OPEN_PERMISSIVE),
        ("CC0 1.0", "CC0-1.0", ora.OPEN_PERMISSIVE),
        ("MIT", "MIT", ora.OPEN_PERMISSIVE),
        ("Apache License 2.0", "Apache-2.0", ora.OPEN_PERMISSIVE),
        ("BSD 3-Clause", "BSD-3-Clause", ora.OPEN_PERMISSIVE),
        ("CC BY-SA 4.0 (Medical Segmentation Decathlon)", "CC-BY-SA-4.0", ora.OPEN_CONDITIONAL),
        ("Open Data Commons Attribution License v1.0", "ODC-By-1.0", ora.OPEN_CONDITIONAL),
        ("Open Database License (ODbL) v1.0", "ODbL-1.0", ora.OPEN_CONDITIONAL),
        ("CC BY 3.0 (TCIA Data Usage Policy; citation required)", "CC-BY-3.0", ora.OPEN_PERMISSIVE),
        ("CC BY-NC-SA 4.0", "CC-BY-NC-SA-4.0", ora.RESTRICTED),
        ("CC BY-NC-ND 4.0", "CC-BY-NC-ND-4.0", ora.RESTRICTED),
    ],
)
def test_spdx_licences_map_to_policy_classes(text, spdx, policy_class):
    assessment = ora.assess_licence(text)
    assert assessment.spdx == spdx
    assert assessment.policy_class == policy_class


@pytest.mark.parametrize(
    "text",
    [
        "Kvasir terms of use: research and educational purposes only; commercial use requires written permission",
        "Stanford AIMI Research Use Agreement: personal, non-commercial research only; no redistribution",
        "RSNA Brain CT Hemorrhage Dataset terms: non-commercial use only (academic research and education)",
        "NLM public research release (no redistribution outside the research group; citation required)",
        "Proprietary vendor licence",
        "These images are not in the public domain.",
    ],
)
def test_research_only_and_non_commercial_terms_are_restricted(text):
    assessment = ora.assess_licence(text)
    assert assessment.policy_class == ora.RESTRICTED
    assert assessment.reasons


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "No licence file in the archive and no official source matched",
        "CREATIS ACDC public research release; mandatory citation; explicit licence terms not published",
        "No restrictions on use; attribution required (NIH Clinical Center)",
    ],
)
def test_unrecognised_terms_are_never_open(text):
    assessment = ora.assess_licence(text)
    assert assessment.policy_class in {ora.UNKNOWN, ora.NOT_IN_POLICY}
    assert assessment.policy_class not in {ora.OPEN_PERMISSIVE, ora.OPEN_CONDITIONAL}


def test_a_restriction_wins_over_an_open_spdx_named_in_the_same_text():
    assessment = ora.assess_licence("CC BY 4.0, but commercial use forbidden without prior written permission")
    assert assessment.policy_class == ora.RESTRICTED


def test_additional_data_usage_terms_are_flagged():
    assessment = ora.assess_licence("CC BY 4.0 with the ISLES'22 data usage policy")
    assert assessment.spdx == "CC-BY-4.0"
    assert assessment.additional_terms is True


def _evidence(tmp_path: Path, resource_id: str, spdx: str, **extra) -> dict:
    path = tmp_path / "evidence" / f"{resource_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"license": spdx}), encoding="utf-8")
    entry = {
        "resource_id": resource_id,
        "licence_spdx": spdx,
        "evidence_path": path.relative_to(tmp_path).as_posix(),
        "evidence_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "evidence_url": "https://zenodo.org/api/records/1",
        "retrieved_on": "2026-12-11",
    }
    entry.update(extra)
    return entry


def test_open_licence_without_publisher_evidence_is_not_verified(tmp_path):
    status, blockers = ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=None, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "LICENCE_EVIDENCE_MISSING" in blockers


def test_open_licence_with_matching_hash_bound_evidence_is_verified(tmp_path):
    evidence = _evidence(tmp_path, "hc18", "CC-BY-4.0")
    status, blockers = ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=evidence, root=tmp_path)
    assert (status, blockers) == (ora.VERIFIED_OPEN_REUSE, [])


def test_tampered_evidence_fails_closed(tmp_path):
    evidence = _evidence(tmp_path, "hc18", "CC-BY-4.0")
    (tmp_path / evidence["evidence_path"]).write_text("{}", encoding="utf-8")
    status, blockers = ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=evidence, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "LICENCE_EVIDENCE_HASH_MISMATCH" in blockers


def test_evidence_naming_a_different_licence_fails_closed(tmp_path):
    evidence = _evidence(tmp_path, "arcade", "CC-BY-4.0")
    status, blockers = ora.resource_status(ora.assess_licence("CC0 1.0"), in_use=True, evidence=evidence, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "LICENCE_EVIDENCE_CONTRADICTS_REGISTRY" in blockers


def test_evidence_outside_the_root_is_rejected(tmp_path):
    evidence = _evidence(tmp_path, "hc18", "CC-BY-4.0")
    evidence["evidence_path"] = "../outside.json"
    status, blockers = ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=evidence, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "LICENCE_EVIDENCE_UNAVAILABLE" in blockers


def test_share_alike_needs_documented_obligations(tmp_path):
    assessment = ora.assess_licence("CC BY-SA 4.0 (Medical Segmentation Decathlon)")
    bare = _evidence(tmp_path, "msd", "CC-BY-SA-4.0")
    status, blockers = ora.resource_status(assessment, in_use=True, evidence=bare, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "SHARE_ALIKE_OBLIGATIONS_NOT_DOCUMENTED" in blockers
    documented = _evidence(tmp_path, "msd", "CC-BY-SA-4.0", obligations={"attribution": "Antonelli et al. 2022", "share_alike": "derived datasets under CC BY-SA 4.0"})
    assert ora.resource_status(assessment, in_use=True, evidence=documented, root=tmp_path) == (ora.VERIFIED_OPEN_REUSE, [])


def test_additional_terms_need_review_before_verification(tmp_path):
    assessment = ora.assess_licence("CC BY 4.0 with the ISLES'22 data usage policy")
    evidence = _evidence(tmp_path, "isles", "CC-BY-4.0")
    status, blockers = ora.resource_status(assessment, in_use=True, evidence=evidence, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "ADDITIONAL_TERMS_NOT_REVIEWED" in blockers


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"license": {"name": "Creative Commons Attribution 4.0 International Public License"}}, {"CC-BY-4.0"}),
        ({"license": {"name": "Open Data Commons Attribution License v1.0"}}, {"ODC-By-1.0"}),
        ({"data": {"embeds": {"license": {"data": {"id": "563c1cf88c5e", "attributes": {
            "name": "CC-By Attribution 4.0 International", "url": "https://creativecommons.org/licenses/by/4.0/legalcode"}}}}}},
         {"CC-BY-4.0"}),
        ({"data": {"attributes": {"rightsList": [{"rightsUri": "info:eu-repo/semantics/openAccess"},
                                                  {"rightsIdentifier": "cc0-1.0"}]}}}, {"CC0-1.0"}),
        ({"data": {"attributes": {"rightsList": [{"rightsUri": "http://creativecommons.org/licenses/by/4.0/legalcode"}]}}}, {"CC-BY-4.0"}),
        ({"relatedIdentifiers": [{"url": "https://creativecommons.org/licenses/by/4.0/"}]}, set()),
        ({"name": "Hippocampus", "licence": "CC-BY-SA 4.0"}, {"CC-BY-SA-4.0"}),
    ],
)
def test_publisher_metadata_licences_are_read_only_from_licence_fields(payload, expected):
    assert ora.extract_evidence_licences(payload) == expected


def test_restrictive_additional_terms_quarantine_an_open_licence(tmp_path):
    assessment = ora.assess_licence("CC BY 4.0 with the ISLES'22 data usage policy")
    evidence = {"resource_id": "isles-2022", "licence_spdx": "CC-BY-4.0", "additional_terms_reviewed": True,
                "additional_terms_outcome": "RESTRICTIVE", "additional_terms_reasons": ["NO_REDISTRIBUTION"]}
    status, blockers = ora.resource_status(assessment, in_use=True, evidence=evidence, root=tmp_path)
    assert status == ora.QUARANTINE_RESTRICTED
    assert blockers == ["NO_REDISTRIBUTION"]


def test_in_archive_evidence_needs_a_verified_archive(tmp_path):
    assessment = ora.assess_licence("CC BY 4.0")
    evidence = _evidence(tmp_path, "x", "CC-BY-4.0", evidence_kind="in_archive", archive_authenticity_verified=False)
    status, blockers = ora.resource_status(assessment, in_use=True, evidence=evidence, root=tmp_path)
    assert status == ora.VERIFY_EXISTING_LICENCE
    assert "ARCHIVE_AUTHENTICITY_NOT_VERIFIED" in blockers


def test_recorded_evidence_is_hash_bound_never_overwritten_and_verifies(tmp_path):
    payload = json.dumps({"data": {"attributes": {"rightsList": [{"rightsIdentifier": "cc-by-4.0"}]}}}).encode()
    entry = ora.record_evidence(tmp_path, "hc18-fetal-head", payload, source="https://api.datacite.org/dois/10.5281/zenodo.1327317",
                                spdx="CC-BY-4.0", kind="publisher_api", retrieved_on="2026-12-11")
    assert (tmp_path / entry["evidence_path"]).read_bytes() == payload
    assert entry["evidence_sha256"] == hashlib.sha256(payload).hexdigest()
    manifest = json.loads((tmp_path / ora.EVIDENCE_MANIFEST).read_text(encoding="utf-8"))
    assert [e["resource_id"] for e in manifest["evidence"]] == ["hc18-fetal-head"]
    assert ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=entry, root=tmp_path) == (ora.VERIFIED_OPEN_REUSE, [])
    with pytest.raises(FileExistsError):
        ora.record_evidence(tmp_path, "hc18-fetal-head", payload, source="https://api.datacite.org/dois/10.5281/zenodo.1327317",
                            spdx="CC-BY-4.0", kind="publisher_api", retrieved_on="2026-12-11")
    with pytest.raises(ValueError):
        ora.record_evidence(tmp_path, "hc18-fetal-head", payload, source="https://example.org/x", spdx="CC0-1.0",
                            kind="publisher_api", retrieved_on="2026-12-12")
    later = ora.record_evidence(tmp_path, "hc18-fetal-head", payload, source="https://api.datacite.org/dois/other",
                                spdx="CC-BY-4.0", kind="publisher_api", retrieved_on="2026-12-12")
    assert later["superseded_evidence"] == [entry["evidence_path"]]
    assert (tmp_path / entry["evidence_path"]).is_file()


def test_restricted_and_unknown_resources_are_quarantined_or_blocked(tmp_path):
    restricted = ora.assess_licence("CC BY-NC-SA 4.0")
    assert ora.resource_status(restricted, in_use=True, evidence=None, root=tmp_path)[0] == ora.QUARANTINE_RESTRICTED
    unknown = ora.assess_licence(None)
    assert ora.resource_status(unknown, in_use=True, evidence=None, root=tmp_path)[0] == ora.QUARANTINE_RESTRICTED
    assert ora.resource_status(unknown, in_use=False, evidence=None, root=tmp_path)[0] == ora.BLOCKED_UNVERIFIABLE


def test_owner_authorisation_never_makes_a_restricted_licence_open(tmp_path):
    dataset = {
        "id": "kvasir-v2",
        "license": {
            "status": "VERIFIED",
            "name": "Kvasir terms of use: research and educational purposes only",
            "authorization_status": "VERIFIED",
            "authorized_by": "project owner (chat instruction)",
        },
        "tasks": [{"task_id": "kvasir-v2-8class", "training_eligible": True}],
    }
    row = ora.dataset_row(dataset, evidence_by_id={}, root=tmp_path)
    assert row["verification_status"] == ora.QUARANTINE_RESTRICTED


def test_model_lineage_is_blocked_by_a_restricted_dataset_or_unrecorded_weights():
    statuses = {"kvasir-v2": ora.QUARANTINE_RESTRICTED, "uci-heart-disease": ora.VERIFIED_OPEN_REUSE}
    task_to_dataset = {"kvasir-v2-8class": "kvasir-v2", "uci-heart-disease": "uci-heart-disease"}
    kvasir = {
        "model_id": "gi_kvasir_v2_classifier",
        "framework": "torchvision resnet18",
        "artifact_bundle": {"split_manifest_path": "_derived/datasets/kvasir-v2-8class/samples.csv", "dataset_license": "research only"},
    }
    lineage = ora.model_lineage(kvasir, task_to_dataset, statuses)
    assert lineage["lineage_status"] == ora.BLOCKED_LINEAGE
    assert "DATASET_NOT_VERIFIED_OPEN:kvasir-v2" in lineage["blockers"]
    assert "WEIGHT_LINEAGE_UNRECORDED" in lineage["blockers"]

    tabular = {
        "model_id": "tabular_heart_disease_uci",
        "framework": "scikit-learn (logistic)",
        "artifact_bundle": {"split_manifest_path": "_derived/datasets/uci-heart-disease/samples.csv", "dataset_license": "CC BY 4.0"},
    }
    lineage = ora.model_lineage(tabular, task_to_dataset, statuses)
    assert (lineage["lineage_status"], lineage["blockers"]) == (ora.BLOCKED_LINEAGE, ["WEIGHT_LINEAGE_UNRECORDED"])


def test_imagenet_pretraining_blocks_open_lineage():
    model = {
        "model_id": "polyp",
        "framework": "U-Net decoder over ImageNet ResNet-18 encoder",
        "artifact_bundle": {"split_manifest_path": "_derived/datasets/t/samples.csv"},
    }
    lineage = ora.model_lineage(model, {"t": "d"}, {"d": ora.VERIFIED_OPEN_REUSE})
    assert lineage["lineage_status"] == ora.BLOCKED_LINEAGE
    assert "WEIGHTS_IMAGENET_ARTIFACT_UNVERIFIED" in lineage["blockers"]


def test_an_alias_links_a_model_to_its_registered_dataset_when_the_licences_agree():
    aliases = {"derived_manifests": {"msd-hippocampus": "msd-task04-hippocampus"}, "models": {"tabular_heart_disease_uci": "uci-heart-disease"}}
    licences = {"msd-task04-hippocampus": "CC BY-SA 4.0 (Medical Segmentation Decathlon)", "uci-heart-disease": "CC BY 4.0"}
    hippocampus = {
        "model_id": "mri_hippocampus_segresnet",
        "framework": "scikit-learn",
        "artifact_bundle": {"split_manifest_path": "_derived/datasets/msd-hippocampus/manifest.json",
                            "dataset_license": "CC BY-SA 4.0 (Medical Segmentation Decathlon Task04 Hippocampus)"},
    }
    lineage = ora.model_lineage(hippocampus, {}, {"msd-task04-hippocampus": ora.VERIFIED_OPEN_REUSE}, aliases=aliases, licence_by_dataset=licences)
    assert lineage["training_datasets"] == ["msd-task04-hippocampus"]
    assert lineage["lineage_status"] == ora.BLOCKED_LINEAGE
    assert lineage["blockers"] == ["WEIGHT_LINEAGE_UNRECORDED"]
    tabular = {"model_id": "tabular_heart_disease_uci", "framework": "scikit-learn (logistic)",
               "artifact_bundle": {"split_manifest_path": "docs/validation/models/x.json", "dataset_license": "CC BY 4.0"}}
    lineage = ora.model_lineage(tabular, {}, {"uci-heart-disease": ora.VERIFIED_OPEN_REUSE}, aliases=aliases, licence_by_dataset=licences)
    assert (lineage["training_datasets"], lineage["lineage_status"]) == (["uci-heart-disease"], ora.BLOCKED_LINEAGE)


def test_an_alias_whose_licence_contradicts_the_model_record_fails_closed():
    aliases = {"derived_manifests": {}, "models": {"m": "uci-heart-disease"}}
    model = {"model_id": "m", "framework": "scikit-learn", "artifact_bundle": {"dataset_license": "CC BY-NC 4.0"}}
    lineage = ora.model_lineage(model, {}, {"uci-heart-disease": ora.VERIFIED_OPEN_REUSE}, aliases=aliases,
                                licence_by_dataset={"uci-heart-disease": "CC BY 4.0"})
    assert lineage["lineage_status"] == ora.BLOCKED_LINEAGE
    assert "LINEAGE_ALIAS_LICENCE_MISMATCH:uci-heart-disease" in lineage["blockers"]


def test_a_model_without_resolvable_training_data_is_blocked():
    model = {"model_id": "x", "framework": "scikit-learn (logistic)", "artifact_bundle": {}}
    lineage = ora.model_lineage(model, {}, {})
    assert lineage["lineage_status"] == ora.BLOCKED_LINEAGE
    assert "TRAINING_DATA_LINEAGE_UNRESOLVED" in lineage["blockers"]


def test_release_validation_fails_closed_for_any_active_resource_that_is_not_verified_open():
    rows = [
        {"resource_id": "a", "verification_status": ora.VERIFIED_OPEN_REUSE, "active_in_release": True},
        {"resource_id": "b", "verification_status": ora.VERIFY_EXISTING_LICENCE, "active_in_release": True},
        {"resource_id": "c", "verification_status": ora.QUARANTINE_RESTRICTED, "active_in_release": False},
    ]
    lineages = [
        {"model_id": "m1", "lineage_status": ora.OPEN_LINEAGE, "active_in_release": True},
        {"model_id": "m2", "lineage_status": ora.BLOCKED_LINEAGE, "active_in_release": True},
    ]
    errors = ora.validate_open_release(rows, lineages)
    assert errors == ["RESOURCE_NOT_VERIFIED_OPEN:b", "MODEL_LINEAGE_NOT_OPEN:m2"]
    assert ora.validate_open_release(rows[:1], lineages[:1]) == []


def test_generated_reports_match_the_committed_copies():
    root = Path(__file__).resolve().parents[2]
    audit = ora.build_audit(root)
    for relative, content in ora.render_reports(audit).items():
        committed = root / ora.REPORT_DIR / relative
        assert committed.is_file(), relative
        assert committed.read_text(encoding="utf-8") == content, f"{relative} is stale; rerun python -m scripts.open_resource_audit write"


@pytest.mark.parametrize(("format_name", "document"), [
    ("html", b"<html><head><script>ignore</script></head><p>Licensed under <a>CC BY 3.0</a>.</p></html>"),
    ("text", b"# Publisher release 1\\n\\nLicensed under CC BY 3.0.\\n"),
])
def test_reviewed_publisher_documents_do_not_require_a_dataset_checksum(tmp_path, format_name, document):
    evidence = ora.record_evidence(
        tmp_path, "sample", document,
        source="https://example.org/releases/1", spdx="CC-BY-3.0", kind="publisher_document",
        retrieved_on="2026-12-11", document_format=format_name, publisher="Example publisher",
        resource_version="1", licence_text="Licensed under CC BY 3.0.",
    )
    row = ora.dataset_row(
        {"id": "sample", "license": {"name": "CC BY 3.0"},
         "tasks": [{"task_id": "example", "training_eligible": True}]},
        evidence_by_id={"sample": evidence}, root=tmp_path,
    )
    assert row["verification_status"] == ora.VERIFIED_OPEN_REUSE
    assert row["verification_dimensions"] == {
        "licence": "VERIFIED",
        "provenance": "PUBLISHER_LICENCE_SOURCE_RECORDED",
        "integrity": "NOT_ASSESSED",
        "privacy": "NOT_ASSESSED",
        "training_eligibility": "NOT_ASSESSED",
        "runtime_compatibility": "NOT_ASSESSED",
    }


@pytest.mark.parametrize(("document", "statement"), [
    (b"<script>Licensed under CC BY 3.0.</script><p>Research only.</p>", "Licensed under CC BY 3.0."),
    (b"<p>CC BY 3.0, academic-only.</p>", "CC BY 3.0, academic-only."),
    (b"<p>Licensed under CC BY 4.0.</p>", "Licensed under CC BY 3.0."),
])
def test_html_rejects_hidden_mismatched_and_restrictive_statements(tmp_path, document, statement):
    with pytest.raises(ValueError, match="expected only"):
        ora.record_evidence(
            tmp_path, "sample", document,
            source="https://example.org/releases/1", spdx="CC-BY-3.0", kind="publisher_document",
            retrieved_on="2026-12-11", document_format="html", publisher="Example publisher",
            resource_version="1", licence_text=statement,
        )
    assert not (tmp_path / ora.EVIDENCE_DIR).exists()


def test_publisher_excerpt_requires_the_source_document_digest(tmp_path):
    statement = "Licensed under CC BY 4.0."
    entry = ora.record_evidence(
        tmp_path, "sample", statement.encode(), source="https://example.org/releases/1",
        spdx="CC-BY-4.0", kind="publisher_excerpt", retrieved_on="2026-12-11",
        document_format="text", publisher="Example publisher", resource_version="1", licence_text=statement,
    )
    assert ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=entry, root=tmp_path) == (
        ora.VERIFY_EXISTING_LICENCE, ["LICENCE_EVIDENCE_PROVENANCE_INCOMPLETE"],
    )


def test_from_scratch_receipt_must_match_the_exact_checkpoint(tmp_path):
    model = _from_scratch_root(tmp_path)
    model["artifact_bundle"].update(split_manifest_path="_derived/datasets/sample/samples.csv", dataset_license="CC BY 4.0")
    ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-11", reproduction_receipt=_reproduction(tmp_path, model))
    receipt = json.loads((tmp_path / ora.WEIGHT_EVIDENCE).read_text())["models"]["tab"]
    options = {"weight_evidence": receipt, "root": tmp_path}
    source = {"sample": "sample"}
    statuses = {"sample": ora.VERIFIED_OPEN_REUSE}
    assert ora.model_lineage(model, source, statuses, **options)["lineage_status"] == ora.OPEN_LINEAGE
    model["artifact_bundle"]["checkpoint_sha256"] = "2" * 64
    assert ora.model_lineage(model, source, statuses, **options)["blockers"] == ["WEIGHT_TRAINING_RECORD_UNVERIFIED"]


def test_public_domain_needs_a_documented_basis_and_third_party_review(tmp_path):
    statement = "These images are in the public domain."
    evidence = ora.record_evidence(
        tmp_path, "public-domain-example", statement.encode(), source="https://example.gov/version/1",
        spdx=ora.PUBLIC_DOMAIN, kind="publisher_document", document_format="text", retrieved_on="2026-12-11",
        publisher="Example agency", resource_version="1", licence_text=statement,
    )
    assessment = ora.assess_licence(statement)
    assert ora.resource_status(assessment, in_use=True, evidence=evidence, root=tmp_path) == (
        ora.VERIFY_EXISTING_LICENCE, ["PUBLIC_DOMAIN_BASIS_NOT_VERIFIED"],
    )
    evidence["public_domain"] = {"jurisdiction": "Example jurisdiction", "basis": "Publisher documented government work",
                                 "third_party_rights_reviewed": True}
    assert ora.resource_status(assessment, in_use=True, evidence=evidence, root=tmp_path) == (ora.VERIFIED_OPEN_REUSE, [])


def test_open_release_requires_a_declared_component_inventory(tmp_path):
    assert ora._validate_release_components(tmp_path, []) == ["STRICT_OPEN_RELEASE_RESOURCE_MANIFEST_MISSING"]


def test_replacement_matrix_has_one_record_per_registered_dataset():
    audit = ora.build_audit(Path(__file__).resolve().parents[2])
    report = ora.render_reports(audit)["MEDTWIN_RESOURCE_REPLACEMENT_MATRIX.csv"]
    rows = list(csv.DictReader(io.StringIO(report)))
    assert {row["resource_id"] for row in rows} == {row["resource_id"] for row in audit["datasets"]}
    assert len(rows) == len(audit["datasets"])
    assert any(row["resource_id"] == "kvasir-seg" and row["candidate"] == "PolypGen" for row in rows)


def test_publisher_metadata_with_a_restriction_cannot_verify_an_open_dataset(tmp_path):
    data = {"rightsList": [{"rightsIdentifier": "CC-BY-4.0", "rights": "CC BY 4.0, research only"}]}
    with pytest.raises(ValueError, match="RESTRICTED"):
        ora.record_evidence(
            tmp_path, "sample", json.dumps(data).encode(),
            source="https://example.org/releases/1", spdx="CC-BY-4.0", kind="publisher_api",
            retrieved_on="2026-12-11",
        )


def _pretrained_case(root):
    weight, output, source = ("1" * 64, "2" * 64, "3" * 64)
    url = "https://publisher.example/cohorts/13"
    statement = f"## Training datasets\n- {url}"
    text = f"Weights release v1 {weight}\nMIT License\n{statement}"
    artifact = ora.record_evidence(
        root, "pretrained-example", text.encode(), source="https://publisher.example/weights/v1",
        spdx="MIT", kind="publisher_document", retrieved_on="2026-12-11", document_format="text",
        publisher="Example publisher", resource_version="v1", licence_text="MIT License",
    )
    artifact.update({
        "sha256": weight, "redistribution_review": "PERMITTED_WITH_RECORDED_OBLIGATIONS",
        "commercial_use": True, "modification_allowed": True, "training_data_lineage_review": "VERIFIED_OPEN",
        "training_datasets": [{"dataset_id": "cohort", "source_sha256": source, "publisher_reference": url}],
    })
    record = {"model_id": "test", "dataset_version": "fine-tune-v1", "initialization": "PRETRAINED",
              "checkpoint_sha256": output, "starting_weights": [weight]}
    raw = json.dumps(record).encode()
    (root / "run.json").write_bytes(raw)
    receipt = {"initialization": "PRETRAINED", "training_record_path": "run.json",
               "training_record_sha256": hashlib.sha256(raw).hexdigest(), "artifacts": [artifact]}
    model = {"model_id": "test", "artifact_bundle": {"checkpoint_sha256": output, "dataset_version": "fine-tune-v1"}}
    return model, receipt, {"cohort": {"sha256": source, "references": {url}}}


def test_pretrained_weights_require_both_reviewed_permissions_and_exact_open_upstream_data(tmp_path):
    model, receipt, sources = _pretrained_case(tmp_path)
    artifact = receipt["artifacts"][0]
    assert ora._weight_blockers(model, receipt, tmp_path, sources) == []
    for field in ("commercial_use", "modification_allowed"):
        artifact[field] = False
        assert ora._weight_blockers(model, receipt, tmp_path, sources) == ["WEIGHT_ARTIFACT_IDENTITY_OR_RIGHTS_UNVERIFIED"]
        artifact[field] = True
    assert ora._weight_blockers(model, receipt, tmp_path, {}) == ["WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED"]
    artifact.pop("training_datasets")
    assert ora._weight_blockers(model, receipt, tmp_path, sources) == ["WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED"]


@pytest.mark.parametrize("defect", ["other_version", "other_dataset", "publisher_prefix", "unquoted_statement",
                                    "tampered_document", "duplicate_ref", "unknown_dataset"])
def test_inconsistent_weight_training_sources_fail_closed(tmp_path, defect):
    model, receipt, sources = _pretrained_case(tmp_path)
    artifact = receipt["artifacts"][0]
    ref = artifact["training_datasets"][0]
    if defect == "other_version":
        ref["source_sha256"] = "4" * 64
    elif defect == "other_dataset":
        ref["publisher_reference"] = "Other dataset"
    elif defect == "publisher_prefix":
        ref["publisher_reference"] = ref["publisher_reference"][:-1]
        sources["cohort"]["references"] = {ref["publisher_reference"]}
    elif defect == "unquoted_statement":
        artifact["training_data_statement"] = "Altered."
    elif defect == "tampered_document":
        artifact["training_data_evidence"] = {**artifact, "evidence_sha256": "9" * 64}
    elif defect == "duplicate_ref":
        artifact["training_datasets"].append(ref.copy())
    elif defect == "unknown_dataset":
        ref["dataset_id"] = "unreviewed-corpus"
    assert ora._weight_blockers(model, receipt, tmp_path, sources) == ["WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED"]


def test_each_release_error_has_one_resolvable_execution_task():
    audit = ora.build_audit(Path(__file__).resolve().parents[2])
    rows = list(csv.DictReader(io.StringIO(ora.release_task_csv(audit))))
    assert [r["finding"] for r in rows] == audit["release_errors"]
    assert all(all(r[k] for k in ("resource", "organ", "original_restriction", "required_evidence", "implementation_action",
                                  "replacement_candidate", "verification_test", "status")) for r in rows)
    for row in rows:
        target = row["verification_test"].split()[-1]
        assert ora.resource_verdict(audit, target)
        assert "UNKNOWN_AUDIT_RESOURCE" not in ora.resource_verdict(audit, target)
    assert ora.resource_verdict(audit, "dataset:made-up") == ["UNKNOWN_AUDIT_RESOURCE"]
    assert ora.resource_verdict(audit, "dataset:uci-heart-disease") == []
    assert not list(csv.DictReader(io.StringIO(ora.release_task_csv({**audit, "release_errors": []}))))


def test_resource_verdict_still_checks_inactive_models():
    audit = {"models": [{"model_id": "historic", "active_in_release": False, "blockers": ["still-unresolved"]}]}
    assert ora.resource_verdict(audit, "model:historic") == ["still-unresolved"]



def test_validated_model_remains_in_the_release_rights_gate():
    model = {"model_id": "promoted-example", "status": "VALIDATED",
             "artifact_bundle": {"split_manifest_path": "_derived/datasets/known/samples.csv"}}
    lineage = ora.model_lineage(model, {"known": "d"}, {"d": ora.QUARANTINE_RESTRICTED})
    assert lineage["active_in_release"]
    assert ora.validate_open_release([], [lineage]) == ["MODEL_LINEAGE_NOT_OPEN:promoted-example"]



def test_registry_lineage_consumes_the_current_source_digest_and_publisher_rights(tmp_path):
    model, receipt, sources = _pretrained_case(tmp_path)
    model["status"] = "VALIDATED"
    model["artifact_bundle"]["split_manifest_path"] = "_derived/datasets/tune-task/samples.csv"
    reference = next(iter(sources["cohort"]["references"]))
    entry = ora.record_evidence(
        tmp_path, "cohort", b'{"license":"MIT"}', source=reference, spdx="MIT",
        kind="publisher_api", retrieved_on="2026-12-11",
    )
    dataset = {"id": "cohort", "license": {"name": "MIT"}, "source_sha256": sources["cohort"]["sha256"],
               "tasks": [{"task_id": "tune-task"}]}
    def persist(name, payload):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    persist("model_registry/models.json", {"models": [model]})
    persist("dataset_registry/tasks.json", {"datasets": [dataset]})
    persist("rights_registry/resources.json", {"resources": []})
    persist(ora.ALIASES, {})
    persist(ora.EVIDENCE_MANIFEST, {"evidence": [entry]})
    persist(ora.WEIGHT_EVIDENCE, {"models": {"test": receipt}})
    audit = ora.build_audit(tmp_path)
    assert ora.resource_verdict(audit, "model:test") == []
    assert audit["release_errors"] == ["STRICT_OPEN_RELEASE_RESOURCE_MANIFEST_MISSING"]
    sibling = {"id": "other-cohort", "license": {"name": "Research only", "source": reference},
               "source_sha256": "6" * 64}
    persist("dataset_registry/tasks.json", {"datasets": [dataset, sibling]})
    assert "WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED" in ora.resource_verdict(ora.build_audit(tmp_path), "model:test")
    dataset["source_sha256"] = "7" * 64
    persist("dataset_registry/tasks.json", {"datasets": [dataset]})
    audit = ora.build_audit(tmp_path)
    assert ora.resource_verdict(audit, "model:test") == ["WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED"]
    dataset["source_sha256"] = sources["cohort"]["sha256"]
    dataset["license"]["name"] = "Research only"
    persist("dataset_registry/tasks.json", {"datasets": [dataset]})
    audit = ora.build_audit(tmp_path)
    assert "RESOURCE_NOT_VERIFIED_OPEN:cohort" in audit["release_errors"]
    assert "WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED" in ora.resource_verdict(audit, "model:test")


def test_component_manifest_requires_modification_rights(tmp_path):
    path = tmp_path / ora.STRICT_RELEASE_MANIFEST
    path.parent.mkdir()
    path.write_text(json.dumps({"schema_version": "medtwin.strict-open-release.v1",
                                "resources": [{"resource_id": "model-weights", "sha256": "a" * 64}]}))
    row = {"resource_id": "model-weights", "resource_type": "weights", "licence_spdx": "MIT",
           "modification_allowed": False}
    assert "STRICT_OPEN_RESOURCE_MODIFICATION_BLOCKED:model-weights" in ora._validate_release_components(tmp_path, [row])



@pytest.mark.parametrize("extra", ["https://publisher.example/restricted-cohort", "ImageNet"])
def test_omitted_publisher_roster_entry_blocks_the_weights(tmp_path, extra):
    model, receipt, sources = _pretrained_case(tmp_path)
    artifact = receipt["artifacts"][0]
    path = tmp_path / artifact["evidence_path"]
    data = path.read_bytes() + f"\n- {extra}".encode()
    path.write_bytes(data)
    artifact["evidence_sha256"] = hashlib.sha256(data).hexdigest()
    assert ora._weight_blockers(model, receipt, tmp_path, sources) == ["WEIGHT_TRAINING_DATA_EVIDENCE_UNVERIFIED"]


def test_publisher_roster_supports_structured_json_html_and_markdown():
    sha = "1" * 64
    assert ora._publisher_roster(json.dumps({"sha256": sha, "training_datasets": ["a", "b"]}), "json", sha) == ["a", "b"]
    assert ora._publisher_roster(json.dumps({"sha256": "0" * 64, "training_datasets": ["a"]}), "json", sha) is None
    parser = ora._PublisherRosterHTML()
    parser.feed(f"<p>{sha}</p><h2>Training datasets</h2><ul><li>a</li><li>b</li></ul><h2>License</h2>MIT")
    assert ora._publisher_roster("".join(parser.text), "html", sha) == ["a", "b"]
    assert ora._publisher_roster(f"{sha}\n## Training datasets\n- a\n- b\n## License\nMIT", "text", sha) == ["a", "b"]
    assert ora._publisher_roster(f"{sha}\ntrained on a and b", "text", sha) is None
    assert ora._publisher_roster(f"{sha}\n## Training datasets\n- a\nAdditional private sources", "text", sha) is None


def test_cli_runs_as_a_plain_script_without_pythonpath():
    """`python scripts/open_resource_audit.py check` is the documented entry point; it must import its backend helpers."""
    import os
    import subprocess
    import sys

    root = Path(ora.__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    result = subprocess.run([sys.executable, "-I", str(root / "scripts" / "open_resource_audit.py"), "check"],
                            cwd=root, env=env, capture_output=True, text=True, timeout=900, check=False)
    assert "ModuleNotFoundError" not in result.stderr
    assert result.returncode == 0, result.stdout + result.stderr


def _upload_excerpt(tmp_path, url, **extra):
    statement = "Licensed under CC BY 4.0."
    entry = ora.record_evidence(
        tmp_path, "upload", statement.encode(), source=url, spdx="CC-BY-4.0", kind="publisher_excerpt",
        retrieved_on="2026-12-11", document_format="text", publisher="An uploader", resource_version="v4",
        licence_text=statement,
    )
    entry["source_document_sha256"] = "a" * 64
    entry.update(extra)
    return entry


@pytest.mark.parametrize("url", ["https://universe.roboflow.com/someone/bones/dataset/4",
                                 "https://www.kaggle.com/datasets/someone/bones"])
def test_community_upload_licence_needs_upstream_source_rights(tmp_path, url):
    """The uploader's label is not the image publisher's licence (owner policy: no unverified mirrors)."""
    entry = _upload_excerpt(tmp_path, url)
    assert ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=entry, root=tmp_path) == (
        ora.VERIFY_EXISTING_LICENCE, ["UPSTREAM_SOURCE_RIGHTS_UNVERIFIED"],
    )


def _upstream(tmp_path, document=b"Original release. Licensed under CC BY 4.0.", url="https://example.org/original", identity=None):
    (tmp_path / "upstream.txt").write_bytes(document)
    identity = f"Original publisher. Data: {url}" if identity is None else identity
    (tmp_path / "paper.txt").write_text(identity, encoding="utf-8")
    return {
        "rights_outcome": "VERIFIED_OPEN", "evidence_url": url, "retrieved_on": "2026-12-11",
        "publisher": "Original publisher", "resource_version": "1", "licence_text": "CC BY 4.0", "document_format": "text",
        "evidence_path": "upstream.txt", "evidence_sha256": hashlib.sha256(document).hexdigest(),
        "publisher_identity": {"evidence_path": "paper.txt", "document_format": "text",
                               "evidence_sha256": hashlib.sha256((tmp_path / "paper.txt").read_bytes()).hexdigest()},
    }


def _upload_status(tmp_path, upstream, url="https://universe.roboflow.com/someone/bones/dataset/4"):
    entry = _upload_excerpt(tmp_path, url, **({"upstream_source": upstream} if upstream else {}))
    return ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=entry, root=tmp_path)


UPSTREAM_REFUSED = (ora.VERIFY_EXISTING_LICENCE, ["UPSTREAM_SOURCE_RIGHTS_UNVERIFIED"])


def test_community_upload_passes_with_hash_bound_upstream_publisher_evidence(tmp_path):
    assert _upload_status(tmp_path, _upstream(tmp_path)) == (ora.VERIFIED_OPEN_REUSE, [])


def test_changed_upstream_document_is_refused(tmp_path):
    assert _upload_status(tmp_path, dict(_upstream(tmp_path), evidence_sha256="0" * 64)) == UPSTREAM_REFUSED


def test_upstream_document_must_itself_state_the_licence(tmp_path):
    """The reviewer's licence_text is not evidence when the hashed document says nothing about a licence."""
    assert _upload_status(tmp_path, _upstream(tmp_path, document=b"def main(): return 0")) == UPSTREAM_REFUSED


@pytest.mark.parametrize("identity", ["", "Original publisher, no address", "Someone else. Data: https://example.org/original"])
def test_a_self_asserted_mirror_is_not_the_original_publisher(tmp_path, identity):
    """A second document, such as the authors' paper, must name both the publisher and the upstream address."""
    upstream = _upstream(tmp_path, url="https://github.com/someone/mirror", identity=identity or None)
    if not identity:
        upstream.pop("publisher_identity")
    assert _upload_status(tmp_path, upstream) == UPSTREAM_REFUSED


def test_the_licence_document_cannot_vouch_for_its_own_publisher(tmp_path):
    document = b"Original publisher. https://example.org/original Licensed under CC BY 4.0."
    upstream = _upstream(tmp_path, document=document)
    upstream["publisher_identity"] = {key: upstream[key] for key in ("evidence_path", "evidence_sha256", "document_format")}
    assert _upload_status(tmp_path, upstream) == UPSTREAM_REFUSED


@pytest.mark.parametrize("url", ["https://www.kaggle.com./datasets/someone/bones", "https://universe.roboflow.com./someone/bones",
                                 "https://WWW.Kaggle.com/datasets/someone/bones"])
def test_community_hosts_are_recognised_in_every_dns_spelling(tmp_path, url):
    assert _upload_status(tmp_path, None, url=url) == UPSTREAM_REFUSED


def test_original_publisher_excerpt_is_not_a_community_upload(tmp_path):
    entry = _upload_excerpt(tmp_path, "https://archive.ics.uci.edu/dataset/45")
    assert ora.resource_status(ora.assess_licence("CC BY 4.0"), in_use=True, evidence=entry, root=tmp_path) == (
        ora.VERIFIED_OPEN_REUSE, [],
    )


def _from_scratch_root(tmp_path, framework="scikit-learn (logistic)", config_model="tab"):
    run = tmp_path / "artifacts" / "training" / "tab-run"
    run.mkdir(parents=True)
    checkpoint = run / "model.joblib"
    checkpoint.write_bytes(b"fitted coefficients")
    (run / "config.json").write_text(json.dumps({"model_id": config_model, "git": {"commit": "a" * 40,
                                                                                    "working_tree_clean": False}}))
    model = {"model_id": "tab", "framework": framework, "artifact_bundle": {
        "checkpoint_path": "artifacts/training/tab-run/model.joblib",
        "checkpoint_sha256": hashlib.sha256(b"fitted coefficients").hexdigest(), "dataset_version": "d" * 64}}
    (tmp_path / "model_registry").mkdir()
    (tmp_path / "model_registry" / "models.json").write_text(json.dumps({"models": [model]}))
    return model


def _reproduction(tmp_path, model, **changes):
    """A receipt saying the registered checkpoint was rebuilt from the registered data, as the reproduction tools write it."""
    receipt = {
        "schema": "medtwin.checkpoint-reproduction.v1", "model_id": model["model_id"], "method": "REFIT",
        "checkpoint_sha256": model["artifact_bundle"]["checkpoint_sha256"],
        "dataset_version": model["artifact_bundle"]["dataset_version"],
        "initial_state": "NEW_ESTIMATOR", "code": {"commit": "b" * 40, "files_sha256": {"ml_training/tabular.py": "c" * 64}},
        "source_files_sha256": {"data.csv": "e" * 64}, "parameters_compared": 86, "max_absolute_difference": 0.0,
        "held_out_test_evaluated": False, **changes,
    }
    path = tmp_path / "reproduction.json"
    path.write_text(json.dumps(receipt), encoding="utf-8")
    return "reproduction.json"


def _weight_verdict(tmp_path, model):
    receipt = json.loads((tmp_path / ora.WEIGHT_EVIDENCE).read_text())["models"]["tab"]
    return ora._weight_blockers(model, receipt, tmp_path, {})


def test_a_reproduced_checkpoint_passes_the_weight_gate(tmp_path):
    model = _from_scratch_root(tmp_path)
    record = ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-15", reproduction_receipt=_reproduction(tmp_path, model))
    assert (record["initialization"], record["starting_weights"]) == ("FROM_SCRATCH", [])
    assert record["basis"] == "CHECKPOINT_REPRODUCED_FROM_REGISTERED_DATA"
    assert record["run"]["working_tree_clean"] is False
    assert _weight_verdict(tmp_path, model) == []
    with pytest.raises(FileExistsError):
        ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-15", reproduction_receipt="reproduction.json")


@pytest.mark.parametrize("framework", ["scikit-learn (logistic)", "numpy (ml_training/survival.py)", "pytorch"])
def test_a_framework_name_is_not_a_from_scratch_basis(tmp_path, framework):
    """Any estimator can be deserialised and continued; the family name proves nothing about this checkpoint."""
    _from_scratch_root(tmp_path, framework=framework)
    with pytest.raises(ValueError, match="FROM_SCRATCH_BASIS_REQUIRED"):
        ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-15")
    assert not (tmp_path / ora.WEIGHT_EVIDENCE).exists()


@pytest.mark.parametrize("changes", [
    {"max_absolute_difference": 1e-12}, {"max_absolute_difference": None}, {"max_absolute_difference": False},
    {"parameters_compared": 0}, {"checkpoint_sha256": "9" * 64}, {"dataset_version": "other"}, {"model_id": "someone-else"},
    {"method": "TRUST_ME"}, {"initial_state": "RESUMED"}, {"code": {"commit": "main", "files_sha256": {"a.py": "c" * 64}}},
    {"code": {"commit": "b" * 40, "files_sha256": {}}}, {"source_files_sha256": {}}, {"schema": "other"},
    {"held_out_test_evaluated": True},
])
def test_an_inexact_or_unbound_reproduction_is_refused(tmp_path, changes):
    model = _from_scratch_root(tmp_path)
    with pytest.raises(ValueError, match="REPRODUCTION_NOT_VERIFIED"):
        ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-15",
                                reproduction_receipt=_reproduction(tmp_path, model, **changes))
    assert not (tmp_path / ora.WEIGHT_EVIDENCE).exists()


def test_the_gate_rechecks_the_reproduction_receipt(tmp_path):
    model = _from_scratch_root(tmp_path)
    ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-15", reproduction_receipt=_reproduction(tmp_path, model))
    _reproduction(tmp_path, model, max_absolute_difference=0.5)
    assert _weight_verdict(tmp_path, model) == ["WEIGHT_TRAINING_RECORD_UNVERIFIED"]


def test_records_with_the_withdrawn_structural_basis_are_refused(tmp_path):
    """The records of 11 December argued from the framework name; the gate must not accept that basis any more."""
    model = _from_scratch_root(tmp_path)
    bundle = model["artifact_bundle"]
    raw = json.dumps({"model_id": "tab", "initialization": "FROM_SCRATCH", "starting_weights": [],
                      "checkpoint_sha256": bundle["checkpoint_sha256"], "dataset_version": bundle["dataset_version"],
                      "basis": "MODEL_FAMILY_HAS_NO_EXTERNAL_WEIGHTS"}).encode()
    (tmp_path / "old.json").write_bytes(raw)
    receipt = {"initialization": "FROM_SCRATCH", "artifacts": [], "training_record_path": "old.json",
               "training_record_sha256": hashlib.sha256(raw).hexdigest()}
    assert ora._weight_blockers(model, receipt, tmp_path, {}) == ["WEIGHT_TRAINING_RECORD_UNVERIFIED"]


def test_a_new_record_keeps_the_superseded_one(tmp_path):
    model = _from_scratch_root(tmp_path)
    reproduction = _reproduction(tmp_path, model)
    ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-15", reproduction_receipt=reproduction)
    ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-16", reproduction_receipt=reproduction)
    entry = json.loads((tmp_path / ora.WEIGHT_EVIDENCE).read_text())["models"]["tab"]
    assert entry["training_record_path"].endswith("tab-2026-12-16.json")
    assert [Path(item).name for item in entry["superseded_records"]] == ["tab-2026-12-15.json"]
    assert all((tmp_path / item).is_file() for item in entry["superseded_records"])


def test_record_from_scratch_refuses_a_changed_checkpoint_or_another_runs_config(tmp_path):
    model = _from_scratch_root(tmp_path)
    reproduction = _reproduction(tmp_path, model)
    (tmp_path / "artifacts" / "training" / "tab-run" / "model.joblib").write_bytes(b"refitted")
    with pytest.raises(ValueError, match="REGISTERED_CHECKPOINT_HASH_MISMATCH"):
        ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-11", reproduction_receipt=reproduction)
    other = tmp_path / "other"
    other.mkdir()
    reproduction = _reproduction(other, _from_scratch_root(other, config_model="someone-else"))
    with pytest.raises(ValueError, match="RUN_CONFIG_IS_FOR_ANOTHER_MODEL"):
        ora.record_from_scratch(other, "tab", reviewed_on="2026-12-11", reproduction_receipt=reproduction)


def test_a_tampered_from_scratch_record_is_refused(tmp_path):
    model = _from_scratch_root(tmp_path)
    ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-11", reproduction_receipt=_reproduction(tmp_path, model))
    record_path = tmp_path / ora.WEIGHT_LINEAGE_DIR / "tab-2026-12-11.json"
    record_path.write_text(record_path.read_text().replace('"FROM_SCRATCH"', '"PRETRAINED"'))
    assert _weight_verdict(tmp_path, model) == ["WEIGHT_TRAINING_RECORD_UNVERIFIED"]


def _neural_root(tmp_path, trainer_source, *, clean=True, extra_files=None, run=None):
    """A git repository whose registered network was trained at a commit holding `trainer_source`."""
    import subprocess

    model = _from_scratch_root(tmp_path, framework="MONAI SegResNet (PyTorch), 3-D")
    files = {"ml_training/trainer.py": trainer_source, **(extra_files or {})}
    for name, source in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(source)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(git + ["add", *files], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "trainer"], cwd=tmp_path, check=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True, capture_output=True,
                            text=True).stdout.strip()
    (tmp_path / "artifacts" / "training" / "tab-run" / "config.json").write_text(json.dumps(
        {"model_id": "tab", "git": {"commit": commit, "working_tree_clean": clean},
         **({"resumed_from_epoch": None} if run is None else run)}))
    return model


OWN_STATE_TRAINER = "net = SegResNet(init_filters=16)\nnet.load_state_dict(resumed['model'])\nnet.load_state_dict(best_state)\n"
OWN_STATE_LOADS = ["ml_training/trainer.py:2", "ml_training/trainer.py:3"]
LOSS_WEIGHTS_LINE = "weights = np.asarray(config.class_weights, dtype=float)"


def _review(tmp_path, *, files=("ml_training/trainer.py",), acknowledged=(), note="Both loads read this run's own state."):
    return ora.record_from_scratch(tmp_path, "tab", reviewed_on="2026-12-11", trainer_files=list(files), review_note=note,
                                   acknowledged_lines=[*OWN_STATE_LOADS, *acknowledged])


def test_network_from_scratch_needs_a_clean_commit_trainer_review(tmp_path):
    model = _neural_root(tmp_path, OWN_STATE_TRAINER)
    record = _review(tmp_path)
    assert record["basis"] == "TRAINER_CODE_AT_CLEAN_COMMIT"
    assert [item["line"] for item in record["lines_acknowledged"]] == [2, 3]
    assert _weight_verdict(tmp_path, model) == []


def test_every_weight_load_must_be_acknowledged(tmp_path):
    """Listing a load is not reviewing it: this one reads a vendor's file."""
    _neural_root(tmp_path, OWN_STATE_TRAINER + "net.load_state_dict(torch.load('vendor.pt'))\n")
    with pytest.raises(ValueError, match="TRAINER_LINE_NOT_ACKNOWLEDGED:ml_training/trainer.py:4"):
        _review(tmp_path)


@pytest.mark.parametrize("lines", [
    "import torch as t\nstate = t.load('vendor.pt')", "from torch import load\nstate = load('vendor.pt')",
    "from joblib import load as read\nstate = read('vendor.joblib')", "import torch.serialization as s\nstate = s.load('vendor.pt')",
    "import numpy as np\nstate = np.load('vendor.npz')", "state = reader.load('vendor.pt')",
    "import pickle\nstate = pickle.Unpickler(handle).load()", "import torch\nread = torch.load",
    "from torch import load as read\nstates = list(map(read, files))",
    "with torch.no_grad():\n    net.weight.copy_(vendor)", "x = 1\nnet.weight.data = vendor",
    "x = 1\nnet.weight.data[:] = vendor", "x = 1\nnet.weight.data.add_(vendor)", "x = 1\nnet.weight.set_(vendor)",
    "x = 1\nsetattr(net.weight, 'data', vendor)", "import numpy as np\nstate = np.fromfile('vendor.bin')",
    "import numpy as np\nstate = np.memmap('vendor.bin')", "import h5py\nstate = h5py.File('vendor.h5')",
    "x = 1\nstate = open('vendor.bin', 'rb')", "x = 1\nstate = path.read_bytes()", "x = 1\nread = getattr(torch, name)",
    "x = 1\nread = net.__dict__[name]", "x = 1\nread = vars(torch)[name]"])
def test_a_load_is_found_under_any_name(tmp_path, lines):
    _neural_root(tmp_path, OWN_STATE_TRAINER + lines + "\n")
    with pytest.raises(ValueError, match=r"TRAINER_LINE_NOT_ACKNOWLEDGED:ml_training/trainer.py:(4|5)"):
        _review(tmp_path)


@pytest.mark.parametrize("line", ["from torch import *", "import builtins\nbuiltins.exec(source)",
                                  "from builtins import exec as run\nrun(source)", "run = exec\nrun(source)",
                                  "from importlib import import_module as get", "run = getattr(module, 'exec')",
                                  "import builtins\nread = vars(builtins)", "run = __builtins__['exec']",
                                  "run = globals()['exec']", "import operator\nread = operator.attrgetter('load')",
                                  "from operator import methodcaller as call", "run = torch.__getattribute__('load')"])
def test_names_that_cannot_be_followed_are_refused(tmp_path, line):
    _neural_root(tmp_path, OWN_STATE_TRAINER + line + "\n")
    with pytest.raises(ValueError, match="TRAINER_HAS_DYNAMIC_CODE"):
        _review(tmp_path)


@pytest.mark.parametrize("lines", [
    "from json import load\ndef read():\n    from torch import load\n    return load('vendor.pt')",
    "import json\njson = torch\nstate = json.load('vendor.pt')", "import json\ndef read(json):\n    return json.load('vendor.pt')",
    "import json\ndef json():\n    pass", "import json\nfor json in readers:\n    pass",
    "import json\ntry:\n    pass\nexcept OSError as json:\n    pass"])
def test_an_imported_name_with_a_second_meaning_is_refused(tmp_path, lines):
    """Names are followed per file, not per scope, so one name must mean one thing."""
    _neural_root(tmp_path, OWN_STATE_TRAINER + lines + "\n")
    with pytest.raises(ValueError, match="TRAINER_NAME_HAS_TWO_MEANINGS:ml_training/trainer.py:json|:load"):
        _review(tmp_path)


def test_reading_a_package_version_is_not_dynamic_code(tmp_path):
    """ml_training/common.py records library versions this way; the rest of importlib stays refused."""
    model = _neural_root(tmp_path, OWN_STATE_TRAINER + "from importlib.metadata import version\nused = version('torch')\n")
    _review(tmp_path)
    assert _weight_verdict(tmp_path, model) == []


def test_a_json_read_and_a_repeated_import_need_no_acknowledgement(tmp_path):
    model = _neural_root(tmp_path, OWN_STATE_TRAINER + "import json\ndef read(text):\n    import json\n    return json.loads(text)\n")
    _review(tmp_path)
    assert _weight_verdict(tmp_path, model) == []


@pytest.mark.parametrize("line", ["net = resnet18(pretrained=True)", "net = resnet18(weights='IMAGENET1K_V1')",
                                  "state = torch.hub.load('repo', 'model')", "load_coco_initialization(net, path)",
                                  "net = build(weights=vendor_state)", "net = build(weights\n  =\n  vendor_state)",
                                  "net = resnet18(weights=ResNet18_Weights.DEFAULT)", "weights = load_url(URL)",
                                  "factory = importlib.import_module(name)", "factory = __import__('vendor')",
                                  "exec(source)", "net = build(**{'weights': vendor_state})"])
def test_an_external_weight_path_is_refused_even_when_acknowledged(tmp_path, line):
    _neural_root(tmp_path, OWN_STATE_TRAINER + line + "\n")
    with pytest.raises(ValueError, match="TRAINER_HAS_EXTERNAL_WEIGHT_PATH|TRAINER_HAS_DYNAMIC_CODE"):
        _review(tmp_path, acknowledged=["ml_training/trainer.py:4"])
    assert not (tmp_path / ora.WEIGHT_EVIDENCE).exists()


@pytest.mark.parametrize(("statement", "helper"), [
    ("from ml_training.helper import build", "ml_training/helper.py"), ("import ml_training.helper", "ml_training/helper.py"),
    ("from ml_training import helper", "ml_training/helper.py"), ("from .helper import build", "ml_training/helper.py"),
    ("from app.services import serving", "backend/app/services/serving.py")])
def test_an_unreviewed_repository_import_is_refused(tmp_path, statement, helper):
    """A helper that was left out of the review could build and initialise the network."""
    model = _neural_root(tmp_path, OWN_STATE_TRAINER + statement + "\n", extra_files={helper: "def build(): return None\n"})
    with pytest.raises(ValueError, match=f"TRAINER_DEPENDENCY_NOT_REVIEWED:{helper}"):
        _review(tmp_path)
    _review(tmp_path, files=("ml_training/trainer.py", helper))
    assert _weight_verdict(tmp_path, model) == []


def test_a_loss_weight_vector_needs_an_acknowledgement(tmp_path):
    model = _neural_root(tmp_path, OWN_STATE_TRAINER + LOSS_WEIGHTS_LINE + "\n")
    with pytest.raises(ValueError, match="TRAINER_LINE_NOT_ACKNOWLEDGED:ml_training/trainer.py:4"):
        _review(tmp_path)
    record = _review(tmp_path, acknowledged=["ml_training/trainer.py:4"], note="Line 4 is the cross-entropy class-weight vector.")
    assert record["lines_acknowledged"][-1] == {"file": "ml_training/trainer.py", "line": 4, "code": LOSS_WEIGHTS_LINE}
    assert _weight_verdict(tmp_path, model) == []


def test_an_acknowledgement_that_matches_nothing_is_refused(tmp_path):
    _neural_root(tmp_path, OWN_STATE_TRAINER)
    with pytest.raises(ValueError, match="ACKNOWLEDGED_LINE_NEEDS_NO_REVIEW:ml_training/trainer.py:1"):
        _review(tmp_path, acknowledged=["ml_training/trainer.py:1"])


def test_network_trained_from_a_dirty_tree_is_refused(tmp_path):
    _neural_root(tmp_path, OWN_STATE_TRAINER, clean=False)
    with pytest.raises(ValueError, match="TRAINING_CODE_NOT_AT_A_CLEAN_COMMIT"):
        _review(tmp_path)


@pytest.mark.parametrize("run", [{"resumed_from_epoch": 17}, {"resumed_from_epoch": None, "reproducibility": {"resumed": True}},
                                 {"resumed_from_epoch": None, "training": {"resumed_from_epoch": 3}}])
def test_a_resumed_run_needs_a_replay_not_a_code_review(tmp_path, run):
    """The clean commit is that of the last resume; it says nothing about what started the run."""
    _neural_root(tmp_path, OWN_STATE_TRAINER, run=run)
    with pytest.raises(ValueError, match="RESUMED_RUN_NEEDS_A_REPLAY"):
        _review(tmp_path)


def test_a_run_that_does_not_say_whether_it_resumed_is_refused(tmp_path):
    """Trainers so far write the field only when they resume, so its absence is not evidence."""
    _neural_root(tmp_path, OWN_STATE_TRAINER, run={})
    with pytest.raises(ValueError, match="RESUME_STATUS_NOT_RECORDED"):
        _review(tmp_path)


def test_a_review_record_that_does_not_say_whether_the_run_resumed_is_refused(tmp_path):
    """The hippocampus record of 11 December left it out, and the run had resumed twice."""
    model = _neural_root(tmp_path, OWN_STATE_TRAINER)
    _review(tmp_path)
    path = tmp_path / ora.WEIGHT_LINEAGE_DIR / "tab-2026-12-11.json"
    record = json.loads(path.read_text())
    del record["run"]["resumed"]
    path.write_text(json.dumps(record))
    evidence = json.loads((tmp_path / ora.WEIGHT_EVIDENCE).read_text())
    evidence["models"]["tab"]["training_record_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    (tmp_path / ora.WEIGHT_EVIDENCE).write_text(json.dumps(evidence))
    assert _weight_verdict(tmp_path, model) == ["WEIGHT_TRAINING_RECORD_UNVERIFIED"]


def test_network_review_needs_a_note_and_trainer_files(tmp_path):
    _neural_root(tmp_path, OWN_STATE_TRAINER)
    with pytest.raises(ValueError, match="FROM_SCRATCH_BASIS_REQUIRED"):
        _review(tmp_path, note=" ")
