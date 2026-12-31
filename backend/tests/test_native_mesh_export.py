"""Source-coordinate phantom tests; never clinical or registration validation."""
import hashlib
import io
import json
import struct
import nibabel as nib
import numpy as np
import pytest
from app.services import patient_mesh
from app.services.reference_annotations import encode
from app.services.universal_geometry import GeometryRefusal
from app.models.entities import EvidenceStatus, Finding, InferenceRun, ModalityType
from tests.conftest import get_auth_headers


def output():
    mask = np.zeros((8, 8, 8), dtype=np.uint8); mask[2:5, 3:6, 1:4] = 1
    return {"type": "volume_segmentation", "volume_shape_ijk": [8, 8, 8], "voxel_spacing_mm": [1, 2, 3],
            "structures": [{"class_index": 1, "structure": "synthetic_target", "voxels": 27, "volume_ml": .162}],
            "slices": [{"slice_index": k, "segments": [{"class_index": 1, "rle": encode(mask[:, :, k].T.astype(bool))}]} for k in range(8)]}


def contract():
    return {"status": "AVAILABLE", "world_available": True, "coordinate_frame": "RAS_MM", "dimensions_xyz": [8, 8, 8],
            "spacing_xyz_mm": [1, 2, 3], "affine_voxel_to_world": [[0, -2, 0, 100], [1, 0, 0, -20], [0, 0, -3, 50], [0, 0, 0, 1]]}


def test_native_phantom_rotation_translation_reflection_and_glb_units():
    original = output(); frozen = json.dumps(original, sort_keys=True)
    surfaces = patient_mesh.world_surfaces(original, contract(), {"source_file_sha256": "a"*64, "run_id": 1})
    assert surfaces["source_frame_status"] == "SOURCE_FRAME_VERIFIED"
    assert surfaces["registration_status"] == "REGISTRATION_UNAVAILABLE"
    np.testing.assert_allclose(surfaces["surfaces"][0]["bounds_ras_mm"], [[89, -18.5, 39.5], [95, -15.5, 48.5]], atol=.011)
    blob = patient_mesh.glb(surfaces)
    assert struct.unpack("<4sII", blob[:12]) == (b"glTF", 2, len(blob))
    length = struct.unpack("<I", blob[12:16])[0]
    doc = json.loads(blob[20:20+length]); start = 28+length
    view = doc["bufferViews"][0]
    positions = np.frombuffer(blob, dtype="<f4", count=view["byteLength"]//4, offset=start+view["byteOffset"]).reshape(-1, 3)
    source_points = np.asarray(surfaces["surfaces"][0]["vertices_mm"]).reshape(-1, 3)
    expected = (np.c_[source_points, np.ones(len(source_points))] @ patient_mesh.RAS_MM_TO_GLTF_METRES.T)[:, :3]
    np.testing.assert_allclose(positions, expected, atol=1e-7)
    assert doc["nodes"][0]["name"] == "synthetic_target"
    assert doc["extras"]["source"]["source_file_sha256"] == "a"*64
    assert json.dumps(original, sort_keys=True) == frozen


def test_small_omitted_structures_are_explicit_in_mesh_manifest():
    original = output()
    original["structures"].append({"class_index": 2, "structure": "tiny_synthetic_target", "voxels": 1, "volume_ml": .006})
    plane = np.zeros((8, 8), dtype=bool); plane[0, 0] = True
    original["slices"][0]["segments"].append({"class_index": 2, "rle": encode(plane)})
    result = patient_mesh.world_surfaces(original, contract(), {})
    assert result["structures_without_surface"] == ["tiny_synthetic_target"]
    raw = patient_mesh.glb(result); size = struct.unpack("<I", raw[12:16])[0]
    assert json.loads(raw[20:20+size])["extras"]["structures_without_surface"] == ["tiny_synthetic_target"]


@pytest.mark.parametrize("handedness", [1, -1])
def test_glb_exterior_winding_and_unrounded_source_voxels(handedness):
    original, source = output(), contract()
    # A sheared, anisotropic grid with millimetre units. Integer and half-integer
    # source positions must survive serialization in either orientation.
    matrix = np.array([[.374, .318, 0, 13.], [0, .684, 0, -9.],
                       [0, 0, handedness * 1.127, 21.], [0, 0, 0, 1.]])
    source["affine_voxel_to_world"] = matrix.tolist()
    spacing = np.linalg.norm(matrix[:3, :3], axis=0).tolist()
    source["spacing_xyz_mm"] = spacing
    original["voxel_spacing_mm"] = spacing
    original["structures"][0]["volume_ml"] = round(27 * np.prod(spacing) / 1000, 3)
    result = patient_mesh.world_surfaces(original, source, {})
    surface = result["surfaces"][0]
    points = np.asarray(surface["vertices_mm"]).reshape(-1, 3)
    source_voxels = (points - matrix[:3, 3]) @ np.linalg.inv(matrix[:3, :3]).T
    np.testing.assert_allclose(source_voxels * 2, np.round(source_voxels * 2), rtol=0, atol=1e-7)
    np.testing.assert_allclose(source_voxels.min(0), [1.5, 2.5, .5])
    np.testing.assert_allclose(source_voxels.max(0), [4.5, 5.5, 3.5])
    expected_volume_ml = 27 * abs(np.linalg.det(matrix[:3, :3])) / 1000
    assert surface["volume_ml"] == pytest.approx(expected_volume_ml)
    assert surface["stored_volume_ml"] == original["structures"][0]["volume_ml"]
    raw = patient_mesh.glb(result)
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + size])
    node = doc["nodes"][0]
    assert node["extras"]["source_mask_volume_ml"] == pytest.approx(expected_volume_ml)
    primitive = doc["meshes"][node["mesh"]]["primitives"][0]

    def read(accessor_index, dtype, columns):
        accessor = doc["accessors"][accessor_index]
        view = doc["bufferViews"][accessor["bufferView"]]
        return np.frombuffer(raw, dtype=dtype, count=accessor["count"] * columns,
                             offset=28 + size + view["byteOffset"]).reshape(-1, columns)

    vertices = read(primitive["attributes"]["POSITION"], "<f4", 3).astype(float)
    indices = read(primitive["indices"], "<u4", 1).reshape(-1, 3)
    a, b, c = vertices[indices].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    assert np.all(np.einsum("ij,ij->i", normals, a - vertices.mean(axis=0)) > 0)


@pytest.mark.parametrize("change,code", [("world", "SOURCE_FRAME_UNAVAILABLE"), ("shape", "MASK_GRID_MISMATCH"), ("spacing", "MASK_SPACING_MISMATCH"), ("affine", "NONINVERTIBLE_GEOMETRY"), ("label", "ANATOMICAL_LABEL_UNVERIFIED")])
def test_invalid_source_geometry_refused(change, code):
    spec, source = output(), contract()
    if change == "world": source["world_available"] = False
    if change == "shape": source["dimensions_xyz"] = [9, 8, 8]
    if change == "spacing": spec["voxel_spacing_mm"] = [1, 1, 1]
    if change == "affine": source["affine_voxel_to_world"] = np.zeros((4, 4)).tolist()
    if change == "label": spec["structures"][0]["class_index"] = 999
    with pytest.raises(GeometryRefusal) as failure: patient_mesh.world_surfaces(spec, source, {})
    # A malformed homogeneous matrix can be rejected before invertibility is checked.
    assert failure.value.code == code or change == "affine" and failure.value.code == "MALFORMED_GEOMETRY"


@pytest.mark.private_workspace
def test_authenticated_native_export_preserves_output_and_refuses_withdrawn_source(client, db_session, test_users, tmp_path):
    headers = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-MESH"}).json()["id"]
    path = tmp_path / "phantom.nii"
    image = nib.Nifti1Image(np.ones((8, 8, 8), dtype=np.float32), np.array(contract()["affine_voxel_to_world"]))
    image.header.set_xyzt_units("mm"); nib.save(image, path)
    upload = client.post(f"/api/v1/cases/{case}/uploads", headers=headers, data={"deidentified": "true"}, files={"file": ("synthetic.nii", path.read_bytes(), "application/octet-stream")})
    assert upload.status_code == 201, upload.text
    run = InferenceRun(case_id=case, file_id=upload.json()["id"], modality=ModalityType.IMAGE, model_name="fixture", model_version="synthetic-v1", preprocessing_version="native", status=EvidenceStatus.COMPLETED)
    db_session.add(run); db_session.flush()
    finding = Finding(case_id=case, inference_run_id=run.id, modality=ModalityType.IMAGE, category="Research", label="Synthetic mask", mapping_status="NOT_REGISTERED", is_demo=True, evidence_provenance={"output": output(), "source_file_sha256": run.file.file_hash})
    db_session.add(finding); db_session.commit()
    endpoint = f"/api/v1/research-inference/{run.id}/mesh.glb"
    assert client.get(endpoint).status_code == 401
    assert client.get(endpoint, headers=get_auth_headers(test_users["clinician_b"])).status_code in {403, 404}
    result = client.get(endpoint, headers=headers)
    assert result.status_code == 200, result.text[:500]
    assert result.content[:4] == b"glTF" and hashlib.sha256(result.content).hexdigest() == result.headers["X-Content-SHA256"]
    assert result.headers["cache-control"] == "no-store"
    assert finding.evidence_provenance["output"] == output()
    from datetime import datetime, timezone
    run.file.withdrawn_at = datetime.now(timezone.utc); db_session.commit()
    assert client.get(endpoint, headers=headers).status_code == 422
    assert client.get(f"/api/v1/research-inference/{run.id}/surfaces?space=voxel", headers=headers).status_code == 422


@pytest.mark.private_workspace
def test_native_dicom_series_uses_original_order_lps_geometry_and_source_hashes(client, db_session, test_users):
    from tests.test_dicom_series import _slice
    from pydicom.uid import generate_uid
    headers = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-SERIES-MESH"}).json()["id"]
    series_uid = generate_uid(); ids = [None] * 4
    for index in [2, 0, 3, 1]:
        image = _slice(series_uid, index*2, index+1, value=100+index)
        content = io.BytesIO(); image.save_as(content, enforce_file_format=True)
        response = client.post(f"/api/v1/cases/{case}/uploads", headers=headers, data={"deidentified": "true"}, files={"file": (f"synthetic-{index}.dcm", content.getvalue(), "application/dicom")})
        assert response.status_code == 201, response.text
        ids[index] = response.json()["id"]
    assembled = client.post(f"/api/v1/cases/{case}/dicom-series/assemble", headers=headers, json={"upload_ids": ids})
    assert assembled.status_code == 200, assembled.text
    report = assembled.json(); assert report["status"] == "ASSEMBLED"
    from app.models.entities import UploadedFile
    hashes = [db_session.get(UploadedFile, identifier).file_hash for identifier in ids]
    run = InferenceRun(case_id=case, file_id=ids[0], modality=ModalityType.IMAGE, model_name="fixture", model_version="synthetic-v1", preprocessing_version="native-series", status=EvidenceStatus.COMPLETED)
    db_session.add(run); db_session.flush()
    mask = np.zeros((4, 4, 4), dtype=bool); mask[1:3, 1:3, 1:3] = True
    stored = {"type": "volume_segmentation", "volume_shape_ijk": [4, 4, 4], "voxel_spacing_mm": [.7, .8, 2],
              "structures": [{"class_index": 1, "structure": "synthetic_target", "voxels": 8, "volume_ml": .00896}],
              "slices": [{"slice_index": k, "segments": [{"class_index": 1, "rle": encode(mask[:, :, k].T)}]} for k in range(4)]}
    provenance = {"output": stored, "dicom_series": {"ordered_upload_ids": ids, "file_sha256": hashes, "series_reference": report["series_reference"]}}
    finding = Finding(case_id=case, inference_run_id=run.id, modality=ModalityType.IMAGE, category="Synthetic", label="Phantom", mapping_status="NOT_REGISTERED", is_demo=True, evidence_provenance=provenance)
    db_session.add(finding); db_session.commit()
    endpoint = f"/api/v1/research-inference/{run.id}/surfaces"
    response = client.get(endpoint, params={"space": "world"}, headers=headers)
    assert response.status_code == 200, response.text
    surface = response.json()
    assert surface["frame"] == "RAS_MM" and surface["source"]["ordered_upload_ids"] == ids
    np.testing.assert_allclose(surface["surfaces"][0]["bounds_ras_mm"], [[8.25, -22, 1], [9.65, -20.4, 5]], atol=.011)
    legacy_hashes = [db_session.get(UploadedFile, i).file_hash for i in sorted(ids)]
    finding.evidence_provenance = {**provenance, "dicom_series": {**provenance["dicom_series"], "file_sha256": legacy_hashes}}
    db_session.commit()
    assert client.get(endpoint, params={"space": "world"}, headers=headers).json()["source"]["series_file_sha256"] == hashes
    finding.evidence_provenance = {**provenance, "dicom_series": {**finding.evidence_provenance["dicom_series"], "file_sha256_order": "NATIVE_SLICE_ORDER"}}
    db_session.commit()
    mismatch = client.get(endpoint, params={"space": "world"}, headers=headers)
    assert mismatch.status_code == 422 and "SOURCE_HASH_MISMATCH" in mismatch.json()["detail"]
    finding.evidence_provenance = provenance
    db_session.get(UploadedFile, ids[-1]).is_associated = False
    db_session.commit()
    for space in ["world", "voxel"]:
        assert client.get(endpoint, params={"space": space}, headers=headers).status_code == 409
