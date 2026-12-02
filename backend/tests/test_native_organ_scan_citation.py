"""Run a registered MRI specialist on a generated volume and resolve its actual case citations."""
import hashlib
import json

import pytest

from app.services import model_registry
from scripts.audit_model_readiness import synthetic_volume_nifti
from tests.conftest import get_auth_headers


def test_hippocampus_scan_citations_follow_real_native_output(client, test_users, tmp_path, monkeypatch, record_testsuite_property):
    model_id = "mri_hippocampus_segresnet"
    organ_id = "organ:neurological:hippocampus"
    model = next(m for m in model_registry._load_registry()["models"] if m["model_id"] == model_id)
    bundle = model["artifact_bundle"]
    if not model_registry._resolve_artifact_path(bundle["checkpoint_path"]).is_file():
        pytest.skip("The registered hippocampus research checkpoint is unavailable on this host.")
    pytest.importorskip("monai")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    headers = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", json={"pseudonymous_id": "SYNTH-HIPPOCAMPUS-CITATION"}, headers=headers)
    assert case.status_code == 201, case.text
    case_id = case.json()["id"]

    # Frozen geometry of the existing MRI engineering phantom. It contains no study or patient voxels.
    path = synthetic_volume_nifti(tmp_path / "phantom.nii.gz", (31, 40, 24), (1, 1, 1),
                                  filled_fraction=0.5, background=10)
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    upload = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (path.name, raw, "application/gzip")},
                         data={"deidentified": "true"}, headers=headers)
    assert upload.status_code == 201, upload.text
    upload_id = upload.json()["id"]
    coverage = client.get("/api/v1/universal/structures/coverage", headers=headers)
    assert coverage.status_code == 200, coverage.text
    organ = next(entry for entry in coverage.json()["items"] if entry["id"] == organ_id)
    assert any(link["model_id"] == model_id for link in organ["models"])
    query = {"case_id": case_id}
    citations = f"/api/v1/universal/structures/coverage/{organ_id}/case-evidence"
    before = client.get(citations, params=query, headers=headers)
    assert before.status_code == 200 and before.json()["total_matches"] == 0

    created = client.post(f"/api/v1/uploads/{upload_id}/automatic-inference", headers=headers, json={
        "task": "segmentation", "anatomy": "brain", "declared_input_type": "BRAIN_MRI_HIPPOCAMPUS_CROP",
        "attest_source_input": True,
    })
    assert created.status_code == 200, created.text
    run = created.json()
    checkpoint = bundle["checkpoint_sha256"]
    assert run["status"] == "COMPLETED" and run["model_name"] == model_id
    assert run["model_version"] == checkpoint[:16]
    provenance = run["research_provenance"]
    assert provenance["source_file_sha256"] == sha and provenance["checkpoint_sha256"] == checkpoint
    assert provenance["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"
    output = run["research_output"]
    assert output["type"] == "volume_segmentation" and output["volume_shape_ijk"] == [31, 40, 24]
    voxel_counts = {row["structure"]: row["voxels"] for row in output["structures"] if row["voxels"] > 0}
    targets = set(voxel_counts)
    assert targets and targets <= {"anterior", "posterior"}, "Expected a nonempty native segmentation on the fixed phantom"

    after = client.get(citations, params=query, headers=headers)
    assert after.status_code == 200, after.text
    result = after.json()
    assert result["case_id"] == case_id and result["organ_id"] == organ_id
    assert {i["label"] for i in result["items"]} == targets
    assert len(result["items"]) == result["total_matches"] == len(targets)
    for item in result["items"]:
        assert item["kind"] == "MODEL_OUTPUT_TARGET" and item["model_id"] == model_id
        assert item["checkpoint_sha256"] == checkpoint and item["source_sha256"] == sha
        assert item["source_file_id"] == upload_id and item["finding_id"] == run["finding_id"]
        assert item["node_id"] == f"finding:{run['finding_id']}"
        assert item["review_status"] == "PENDING_HUMAN_REVIEW"
    record_testsuite_property("hippocampus_checkpoint_sha256", checkpoint)
    record_testsuite_property("hippocampus_fixture_sha256", sha)
    record_testsuite_property("hippocampus_cited_native_voxels", json.dumps(voxel_counts, sort_keys=True))

    withdrawal = client.request("DELETE", f"/api/v1/uploads/{upload_id}", headers=headers,
                                json={"reason": "Withdraw synthetic engineering phantom"})
    assert withdrawal.status_code == 200, withdrawal.text
    withdrawn = client.get(citations, params=query, headers=headers)
    assert withdrawn.status_code == 200 and withdrawn.json()["total_matches"] == 0
