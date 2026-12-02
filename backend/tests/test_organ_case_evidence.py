from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.models.entities import Case, ClinicalReportStatement, EvidenceStatus, Finding, HumanReview, InferenceRun, ModalityType, RepresentationLevel, UploadedFile
from app.routers.universal_structures import router
from app.services import organ_case_evidence, universal_catalogue
from conftest import get_auth_headers


@pytest.fixture
def case(db_session, test_users):
    case = Case(pseudonymous_id=f"organ-{uuid4().hex}", created_by_id=test_users["clinician_a"].id)
    db_session.add(case)
    db_session.flush()
    return case


def source(db, case, modality=ModalityType.REPORT, model="rules-v2", version="v2"):
    upload = UploadedFile(case_id=case.id, filename="sample", stored_filename="sample", file_path="private/fixture",
                          file_hash=uuid4().hex * 2, file_size_bytes=400, mime_type="application/octet-stream",
                          modality=modality, is_associated=True)
    db.add(upload)
    db.flush()
    run = InferenceRun(case_id=case.id, file_id=upload.id, modality=modality, model_name=model,
                       model_version=version, preprocessing_version="test", status=EvidenceStatus.COMPLETED)
    db.add(run)
    db.flush()
    finding = Finding(case_id=case.id, inference_run_id=run.id, modality=modality, category="RESEARCH",
                      label="Synthetic software fixture", mapping_status="UNREGISTERED", is_demo=False,
                      representation_level=RepresentationLevel.L1_GENERIC, review_status=EvidenceStatus.PENDING_HUMAN_REVIEW)
    db.add(finding)
    db.flush()
    return upload, run, finding


def statement(db, case, finding, text, side, start=17):
    result = ClinicalReportStatement(case_id=case.id, finding_id=finding.id, entity="lesion",
                                     negation="NEGATED", temporality="CURRENT", source_span=text,
                                     source_span_start=start, source_span_end=start + len(text), source_page=2,
                                     certainty="CERTAIN", experiencer="PATIENT", laterality=side)
    db.add(result)
    db.flush()
    return result


def lookup(db, case, key, limit=40):
    return organ_case_evidence.lookup(case, db, key, limit)


def test_report_mentions_bind_literal_offsets_and_refuse_incompatible_or_absent_side(case, db_session):
    upload, _, finding = source(db_session, case)
    text = "No lesion in the left kidney."
    s = statement(db_session, case, finding, text, "LEFT")
    statement(db_session, case, finding, "No lesion in the right kidney.", "RIGHT")
    statement(db_session, case, finding, "No lesion in the kidney.", None)
    statement(db_session, case, finding, "Right kidney lesion.", "LEFT")
    statement(db_session, case, finding, "Left kidneybean shape.", "LEFT")
    statement(db_session, case, finding, "Left kidney and right kidney.", None)
    found = lookup(db_session, case, "organ:urinary:left-kidney")
    assert found["total_matches"] == 1
    item = found["items"][0]
    assert item["node_id"] == f"statement:{s.id}" and item["kind"] == "SOURCE_MENTION"
    assert item["assertion"] == "NEGATED" and item["laterality"] == "left"
    assert item["source_start"] == 17 + text.index("left kidney")
    assert item["source_end"] - item["source_start"] == len("left kidney")
    assert item["excerpt"] == text and item["source_span"] == "left kidney"
    assert item["source_sha256"] == upload.file_hash and item["source_page"] == 2
    limited = lookup(db_session, case, "organ:urinary:kidneys", 1)
    assert limited["truncated"] and limited["total_matches"] > len(limited["items"]) == 1


def test_v11_profile_citations_require_a_specific_structure_and_side(case, db_session):
    _, _, finding = source(db_session, case)
    for text, side in [
        ("The left kidney is visible.", "LEFT"), ("The right renal cortex is visible.", "RIGHT"),
        ("The renal cortex is visible.", None), ("The cervix is visible.", None),
        ("S1 and S2 heart sounds. C1, T1, 11 mm and 12 mm were recorded.", None),
        ("The liver was inspected.", None), ("The left kidney lesion measured 11 mm.", "LEFT"),
        ("The left upper lobe is described.", "LEFT"),
    ]:
        statement(db_session, case, finding, text, side)
    for key in [
        "organ:urinary:left-renal-cortex", "organ:maternal-fetal:maternal-cervix",
        "organ:skeletal:c1-vertebra", "organ:skeletal:t1-vertebra",
        "organ:oral-dental:left-upper-medial-incisor", "organ:hepatobiliary:liver-segment-i",
        "organ:respiratory:left-upper-lung-lobe",
    ]:
        assert not lookup(db_session, case, key)["items"]
    for key, phrase, side in [
        ("organ:urinary:left-renal-cortex", "left renal cortex", "LEFT"),
        ("organ:respiratory:left-upper-lung-lobe", "superior lobe of left lung", "LEFT"),
        ("organ:oral-dental:left-upper-medial-incisor", "left upper medial incisor", "LEFT"),
        ("organ:hepatobiliary:liver-segment-i", "liver segment I", None),
        ("organ:maternal-fetal:maternal-cervix", "maternal cervix", None),
    ]:
        text = "The report describes the " + phrase + "."
        s = statement(db_session, case, finding, text, side)
        matches = lookup(db_session, case, key)["items"]
        assert [(m["node_id"], m["source_span"], m["source_start"]) for m in matches] == [
            (f"statement:{s.id}", phrase, 17 + text.index(phrase))]


@pytest.mark.private_workspace
def test_structure_detail_does_not_inherit_system_citations(case, db_session, test_users):
    _, _, finding = source(db_session, case)
    statement(db_session, case, finding, "The left kidney was examined.", "LEFT")
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db_session
    path = "/api/v1/universal/structures/organ:urinary:left-renal-cortex/detail"
    with TestClient(app) as client:
        params = {"case_id": case.id}
        assert client.get(path, params=params).status_code == 401
        assert client.get(path, params=params, headers=get_auth_headers(test_users["clinician_b"])).status_code == 403
        owner = get_auth_headers(test_users["clinician_a"])
        response = client.get(path, params=params, headers=owner)
        assert response.status_code == 200 and response.json()["case_associations"]["items"] == []
        report = statement(db_session, case, finding, "The left renal cortex was examined.", "LEFT")
        associations = client.get(path, params=params, headers=owner).json()["case_associations"]
        assert associations["level"] == "CURATED_PROFILE_SOURCE_CITATIONS"
        assert not associations["exact_structure_mapping"] and not associations["diagnosis_inferred"]
        assert [item["id"] for item in associations["items"]] == [f"statement:{report.id}"]
        atlas_path = path.replace("organ:urinary:left-renal-cortex", "atlas:visceral.renal_cortex_l")
        atlas = client.get(atlas_path, params=params, headers=owner).json()
        assert atlas["organ_coverage"]["profile_ids"] == ["organ:urinary:left-renal-cortex"]
        assert atlas["case_associations"]["level"] == "NO_EXACT_CASE_LINK_FOR_REFERENCE_NODE"
        assert atlas["case_associations"]["items"] == []


def test_native_lobar_output_does_not_supply_another_lobe_or_whole_lung(case, db_session):
    model_id = "ct_totalsegmentator_v2"
    model = next(m for m in universal_catalogue._registry_models() if m["model_id"] == model_id)
    digest = model["artifact_bundle"]["checkpoint_sha256"]
    upload, _, finding = source(db_session, case, ModalityType.IMAGE, model_id, digest[:16])
    finding.evidence_provenance = {
        "source": "MODEL_INFERENCE", "source_file_sha256": upload.file_hash, "checkpoint_sha256": digest,
        "model_id": model_id, "output": {"type": "volume_segmentation", "structures": [
            {"structure": "lung_upper_lobe_left", "voxels": 20}, {"structure": "lung_upper_lobe_right", "voxels": 0},
        ]},
    }
    db_session.flush()
    match, = lookup(db_session, case, "organ:respiratory:left-upper-lung-lobe")["items"]
    assert (match["label"], match["source_sha256"], match["laterality"]) == ("lung_upper_lobe_left", upload.file_hash, "left")
    for suffix in ("left-lower-lung-lobe", "right-upper-lung-lobe", "right-middle-lung-lobe", "left-lung"):
        assert not lookup(db_session, case, "organ:respiratory:" + suffix)["items"]


@pytest.mark.parametrize("state", ["withdrawn", "superseded", "removed", "rejected", "run_failed", "rerun", "wrong_subject", "source_mismatch"])
def test_inactive_or_nonpatient_sources_never_supply_citations(case, db_session, test_users, state):
    upload, run, finding = source(db_session, case)
    row = statement(db_session, case, finding, "Left kidney lesion.", "LEFT")
    if state == "wrong_subject": row.experiencer = "FAMILY"
    elif state == "source_mismatch": finding.evidence_provenance = {"input_hash": "a" * 64}
    elif state == "withdrawn": upload.withdrawn_at = datetime.now(timezone.utc)
    elif state == "superseded": upload.superseded_by_file_id = source(db_session, case)[0].id
    elif state == "removed": upload.is_associated = False
    elif state == "run_failed": run.error_message = "incomplete extraction"
    elif state == "rerun":
        _, newer_run, _ = source(db_session, case)
        newer_run.file_id = upload.id
    else:
        db_session.add(HumanReview(finding_id=finding.id, reviewer_id=test_users["clinician_a"].id,
                                   review_status="REJECTED", original_output_preserved=True))
    db_session.flush()
    assert not lookup(db_session, case, "organ:urinary:left-kidney")["items"]


def test_model_output_binding_uses_present_labels_checkpoint_and_every_input(case, db_session):
    mid = "acdc_cardiac_mri_3d_unet"
    model = next(m for m in universal_catalogue._registry_models() if m["model_id"] == mid)
    digest = model["artifact_bundle"]["checkpoint_sha256"]
    upload, run, finding = source(db_session, case, ModalityType.IMAGE, mid, digest[:16])
    prov = {"source": "MODEL_INFERENCE", "source_file_sha256": upload.file_hash, "model_id": mid,
            "checkpoint_sha256": digest, "output": {"type": "volume_segmentation", "structures": [
                {"structure": "left_ventricular_cavity", "voxels": 20}, {"structure": "right_ventricular_cavity", "voxels": 0}
            ]}}
    finding.evidence_provenance = prov
    db_session.flush()
    left = "organ:cardiovascular:left-ventricle"
    items = lookup(db_session, case, left)["items"]
    assert [(x["kind"], x["label"], x["model_id"], x["checkpoint_sha256"]) for x in items] == [
        ("MODEL_OUTPUT_TARGET", "left_ventricular_cavity", mid, digest)
    ]
    assert not lookup(db_session, case, "organ:cardiovascular:right-ventricle")["items"]
    assert not lookup(db_session, case, "organ:cardiovascular:myocardium")["items"]
    companion = source(db_session, case, ModalityType.IMAGE)[0]
    companion.withdrawn_at = datetime.now(timezone.utc)
    finding.evidence_provenance = {**prov, "companion_file_id": companion.id, "companion_file_sha256": companion.file_hash}
    db_session.flush()
    assert not lookup(db_session, case, left)["items"]
    finding.evidence_provenance = {**prov, "source_file_sha256": "d" * 64}
    db_session.flush()
    assert not lookup(db_session, case, left)["items"]
    changed = "a" * 64
    finding.evidence_provenance = {**prov, "checkpoint_sha256": changed}
    run.model_version = changed[:16]
    db_session.flush()
    assert not lookup(db_session, case, left)["items"]


@pytest.mark.private_workspace
def test_api_scope_binds_case_before_matching_and_excludes_other_sources(case, db_session, test_users):
    other = Case(pseudonymous_id=f"other-{uuid4().hex}", created_by_id=test_users["clinician_b"].id)
    db_session.add(other)
    db_session.flush()
    _, _, private = source(db_session, other)
    statement(db_session, other, private, "Secret phrase: left kidney.", "LEFT")
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db_session
    path = "/api/v1/universal/structures/coverage/organ:urinary:left-kidney/case-evidence"
    with TestClient(app) as client:
        params = {"case_id": case.id}
        assert client.get(path, params=params).status_code == 401
        headers = get_auth_headers(test_users["clinician_a"])
        assert client.get(path, params={"case_id": other.id}, headers=headers).status_code == 403
        own = client.get(path, params=params, headers=headers)
        assert own.status_code == 200 and own.json()["items"] == [] and "Secret phrase" not in own.text
        assert client.get(path, params={**params, "limit": 101}, headers=headers).status_code == 422
        assert client.get(path.replace("left-kidney", "invented"), params=params, headers=headers).status_code == 404


def test_uploaded_report_produces_citation_through_analysis_job(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    report = b"FINDINGS\nThe left kidney shows no hydronephrosis.\n"
    case = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": f"organ-e2e-{uuid4().hex}"})
    assert case.status_code == 201
    case_id = case.json()["id"]
    response = client.post(f"/api/v1/cases/{case_id}/uploads", headers=headers, data={"deidentified": "true"},
                           files={"file": ("organ-research.txt", report, "text/plain")})
    assert response.status_code == 201
    upload = response.json()
    assert client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs", headers=headers).status_code == 201
    path = "/api/v1/universal/structures/coverage/organ:urinary:left-kidney/case-evidence"
    result = client.get(path, params={"case_id": case_id}, headers=headers)
    assert result.status_code == 200
    row = next(r for r in result.json()["items"] if r["label"].lower() == "hydronephrosis")
    assert row["source_file_id"] == upload["id"] and row["source_sha256"] == upload["file_hash"]
    assert row["assertion"] == "NEGATED"
    assert report.decode()[row["source_start"]:row["source_end"]] == row["source_span"] == "left kidney"
