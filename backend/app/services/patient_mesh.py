"""Source-coordinate mesh derivatives. No atlas registration or clinical validation."""
from __future__ import annotations
import hashlib
import json
import struct
import numpy as np
from app.services.universal_geometry import GeometryRefusal, lps_to_ras, validate_affine
from app.services.volume_inference import structure_surfaces

RAS_MM_TO_GLTF_METRES = np.array([[.001, 0, 0, 0], [0, 0, .001, 0], [0, -.001, 0, 0], [0, 0, 0, 1]])


def world_surfaces(output: dict, contract: dict, provenance: dict) -> dict:
    if not contract.get("world_available") or contract.get("status") != "AVAILABLE":
        raise GeometryRefusal("SOURCE_FRAME_UNAVAILABLE", "Coded native geometry with known physical units is required.")
    if list(output.get("volume_shape_ijk", [])) != contract.get("dimensions_xyz"):
        raise GeometryRefusal("MASK_GRID_MISMATCH", "Mask must be restored to the original image grid before meshing.")
    spacing = np.asarray(output.get("voxel_spacing_mm"), dtype=float)
    if spacing.shape != (3,) or not np.allclose(spacing, contract.get("spacing_xyz_mm"), atol=1e-4, rtol=1e-4):
        raise GeometryRefusal("MASK_SPACING_MISMATCH", "Mask spacing differs from its source.")
    labels = output.get("structures", [])
    ids = [s.get("class_index") for s in labels]
    if not labels or len(set(ids)) != len(ids) or any(type(i) is not int or i < 1 or i > 255 for i in ids):
        raise GeometryRefusal("ANATOMICAL_LABEL_UNVERIFIED", "Unique stored label identities from this segmentation run are required.")
    matrix = validate_affine(contract.get("affine_voxel_to_world"))
    if contract.get("coordinate_frame") == "LPS_MM":
        matrix = np.asarray(lps_to_ras(matrix))
    elif contract.get("coordinate_frame") != "RAS_MM":
        raise GeometryRefusal("SOURCE_FRAME_UNAVAILABLE", "Only explicit RAS/LPS millimetre source frames are supported.")
    result = structure_surfaces(output, round_for_display=False)
    if not result["surfaces"]:
        raise GeometryRefusal("EMPTY_MASK", "No nonempty structure large enough for surface extraction exists.")
    determinant = float(np.linalg.det(matrix[:3, :3]))
    voxel_ml = abs(determinant) / 1000
    count = 0
    for surface in result["surfaces"]:
        voxels = np.asarray(surface["vertices_mm"], dtype=float).reshape(-1, 3) / spacing
        points = (np.c_[voxels, np.ones(len(voxels))] @ matrix.T)[:, :3]
        faces = np.asarray(surface["faces"], dtype=np.uint32).reshape(-1, 3)
        # The binary-mask mesher's descent ordering is inward for right-handed
        # cross products. A reflected source affine already reverses that winding.
        if determinant > 0:
            faces = faces[:, [0, 2, 1]]
        count += len(faces)
        if count > 2_000_000 or not np.isfinite(points).all():
            raise GeometryRefusal("MESH_RESOURCE_LIMIT", "Mesh exceeds the bounded finite geometry budget.")
        surface.update(vertices_mm=points.ravel().tolist(), faces=faces.ravel().tolist(),
                       stored_volume_ml=surface["volume_ml"], volume_ml=surface["voxels"] * voxel_ml,
                       bounds_ras_mm=[points.min(axis=0).tolist(), points.max(axis=0).tolist()],
                       label_status="MODEL_PREDICTED_LABEL_NOT_CLINICIAN_CONFIRMED")
    all_bounds = np.array([s["bounds_ras_mm"] for s in result["surfaces"]])
    exported = {s["class_index"] for s in result["surfaces"]}
    result["structures_without_surface"] = sorted(set(result["structures_without_surface"]) | {s["structure"] for s in labels if s["class_index"] not in exported})
    result.update(frame="RAS_MM", extent_mm=(all_bounds[:, 1].max(axis=0) - all_bounds[:, 0].min(axis=0)).tolist(),
                  representation_status="IMAGE_DERIVED_PATIENT_GEOMETRY", source_frame_status="SOURCE_FRAME_VERIFIED",
                  registration_status="REGISTRATION_UNAVAILABLE", source=provenance,
                  voxel_to_ras_mm=matrix.tolist(), ras_mm_to_gltf_metres=RAS_MM_TO_GLTF_METRES.tolist(),
                  native_shape_ijk=output["volume_shape_ijk"],
                  semantics="Research surfaces of the predicted mask in its native scan frame. Volume is the mask voxel count multiplied by the source affine voxel volume. Atlas registration and clinical validation are unavailable.")
    return result


def glb(surfaces: dict) -> bytes:
    if surfaces.get("frame") != "RAS_MM" or surfaces.get("source_frame_status") != "SOURCE_FRAME_VERIFIED":
        raise GeometryRefusal("SOURCE_FRAME_UNAVAILABLE", "A verified native-frame surface is required.")
    binary = bytearray()
    document = {"asset": {"version": "2.0", "generator": "MedTwin source-bound research mesher v2"},
                "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "buffers": [], "bufferViews": [], "accessors": [],
                "extras": {k: surfaces[k] for k in ("representation_status", "source_frame_status", "registration_status", "source", "voxel_to_ras_mm", "ras_mm_to_gltf_metres", "structures_without_surface", "marching_cubes_step_voxels", "semantics")}}
    def accessor(array, kind, component, target):
        offset = len(binary)
        binary.extend(array.tobytes())
        while len(binary) % 4: binary.append(0)
        view = len(document["bufferViews"])
        document["bufferViews"].append({"buffer": 0, "byteOffset": offset, "byteLength": array.nbytes, "target": target})
        item = {"bufferView": view, "componentType": component, "count": len(array), "type": kind}
        if kind == "VEC3": item.update(min=array.min(axis=0).tolist(), max=array.max(axis=0).tolist())
        document["accessors"].append(item)
        return len(document["accessors"]) - 1
    for surface in surfaces["surfaces"]:
        points = np.asarray(surface["vertices_mm"]).reshape(-1, 3)
        points = (np.c_[points, np.ones(len(points))] @ RAS_MM_TO_GLTF_METRES.T)[:, :3].astype("<f4")
        faces = np.asarray(surface["faces"], dtype="<u4")
        a = accessor(points, "VEC3", 5126, 34962)
        b = accessor(faces, "SCALAR", 5125, 34963)
        index = len(document["nodes"])
        document["scenes"][0]["nodes"].append(index)
        document["nodes"].append({"name": surface["structure"], "mesh": index,
            "extras": {"source_label_id": surface["class_index"], "label_status": surface["label_status"],
                       "bounds_ras_mm": surface["bounds_ras_mm"], "source_mask_volume_ml": surface["volume_ml"]}})
        document["meshes"].append({"primitives": [{"attributes": {"POSITION": a}, "indices": b}]})
    document["buffers"] = [{"byteLength": len(binary)}]
    raw = json.dumps(document, separators=(",", ":"), allow_nan=False).encode()
    raw += b" " * (-len(raw) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(raw) + len(binary)) + struct.pack("<I4s", len(raw), b"JSON") + raw + struct.pack("<I4s", len(binary), b"BIN\0") + binary


def mask_digest(output: dict) -> str:
    return hashlib.sha256(json.dumps(output, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
