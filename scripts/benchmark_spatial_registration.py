"""Original synthetic physical-grid benchmark; no third-party or patient dataset.

Known transforms generate the moving image. Held-out point coordinates are used
only after optimization, so image similarity is never substituted for TRE.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import SimpleITK as sitk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.universal_geometry import spatial_contract
from app.services.universal_registration import register_rigid


def _physical_image(volume, affine):
    image = sitk.GetImageFromArray(volume.transpose(2, 1, 0))
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    image.SetSpacing(spacing.tolist())
    image.SetOrigin(affine[:3, 3].tolist())
    image.SetDirection((affine[:3, :3] / spacing).ravel().tolist())
    return image


def _spatial_contract(shape, affine):
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    metadata = {"container": "NIFTI", "dimensions": list(shape), "spacing_mm": spacing.tolist(),
                "affine": affine.tolist(), "qform_code": 1, "sform_code": 1, "spatial_units": "mm"}
    return spatial_contract(metadata, {"kind": "ORIGINAL_SYNTHETIC_CONTROL"})


def _case(angle, shift, source_rotation, *, distinct_grids=False):
    shape = (56, 60, 48)
    c, s = np.cos(source_rotation), np.sin(source_rotation)
    affine = np.array([[c, -s, 0, -40], [s, c, 0, -45], [0, 0, 1, -35], [0, 0, 0, 1.]]) @ np.diag([1.3, 1.6, 2.1, 1])
    indices = np.indices(shape).reshape(3, -1)
    world = affine[:3, :3] @ indices + affine[:3, 3, None]
    centre = (affine @ [*(np.asarray(shape)-1)/2, 1])[:3]
    centres = [centre+[-17, -18, -16], centre+[15, 13, 10], centre+[-10, 18, 24], centre+[18, -14, 22]]
    values = np.zeros(world.shape[1])
    for number, point in enumerate(centres):
        sigma = np.array([5+number, 7-number*.3, 6+number*.7])
        values += (1+number*.37) * np.exp(-.5*np.sum(((world-point[:, None])/sigma[:, None])**2, axis=0))
    fixed = values.reshape(shape).astype(np.float32)
    image = _physical_image(fixed, affine)
    c, s = np.cos(angle), np.sin(angle)
    rotation = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.]])
    known = np.eye(4); known[:3, :3] = rotation; known[:3, 3] = centre-rotation@centre+shift
    transform = sitk.AffineTransform(3); transform.SetMatrix(rotation.ravel().tolist()); transform.SetTranslation(known[:3, 3].tolist())
    moving_shape, moving_affine, reference, check_points = shape, affine, image, centres
    if distinct_grids:
        moving_shape = (54, 56, 52)
        moving_affine = np.eye(4)
        c, s = np.cos(.12), np.sin(.12)
        moving_affine[:3, :3] = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.diag([1.5, 1.8, 1.9])
        moving_affine[:3, 3] = centre + [1., 1., -2.] - moving_affine[:3, :3] @ ((np.asarray(moving_shape) - 1) / 2)
        reference = _physical_image(np.zeros(moving_shape, dtype=np.float32), moving_affine)
        # Probe locations away from the peaks that generated the image signal.
        check_points = [centre + offset for offset in ([14, -16, 18], [-16, -14, 9], [-21, 17, 13], [22, 13, -18])]
    moving = sitk.GetArrayFromImage(sitk.Resample(image, reference, transform, sitk.sitkLinear, 0.)).transpose(2, 1, 0)
    landmarks = [{"moving_ras_mm": point.tolist(), "fixed_ras_mm": (rotation@point+known[:3, 3]).tolist()} for point in check_points]
    return fixed, moving, _spatial_contract(shape, affine), _spatial_contract(moving_shape, moving_affine), landmarks, known


def synthetic_case(angle, shift, source_rotation=0.):
    fixed, moving, contract, _, landmarks, known = _case(angle, shift, source_rotation)
    return fixed, moving, contract, landmarks, known


def main():
    parser = argparse.ArgumentParser()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    parser.add_argument("--output", type=Path, default=ROOT / f"artifacts/benchmarks/spatial-registration-{stamp}.json")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("--output must be a new benchmark file")
    output = {"schema_version": "medtwin.synthetic-registration-benchmark.v1", "data_source": "ORIGINAL_PROGRAMMATIC_SYNTHETIC_FIXTURES_NO_THIRD_PARTY_DATA", "independent_clinical_validation": False,
              "source_code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "SimpleITK_version": sitk.Version_VersionString(), "success_rule": "Each fixed held-out set has mean TRE <=1.0 mm and max TRE <=2.0 mm; synthetic engineering only.", "cases": []}
    output["implementation_sha256"] = {name: hashlib.sha256((ROOT / "backend/app/services" / name).read_bytes()).hexdigest() for name in ["universal_geometry.py", "universal_spatial_io.py", "universal_registration.py"]}
    output["resource_bounds"] = {"optimizer_threads": 2, "optimizer_work_units": 2, "max_sampled_axis": 96, "max_input_voxels_per_source": 32000000, "optimization_budget_seconds": 20}
    cases = [("anisotropic_translation", 0., [3., -2., 1.], 0., False),
             ("anisotropic_rigid_rotation", .06, [2., -1.5, 1.], 0., False),
             ("oblique_source_grid", -.045, [-2., 1., 1.5], .25, False),
             ("distinct_physical_grids", .08, [2.5, -2., 1.5], -.08, True)]
    for name, angle, shift, source_rotation, distinct_grids in cases:
        fixed, moving, fixed_contract, moving_contract, landmarks, known = _case(
            angle, np.asarray(shift), source_rotation, distinct_grids=distinct_grids)
        result = register_rigid(fixed, fixed_contract, moving, moving_contract, landmarks=landmarks,
                                landmark_source="SYNTHETIC_KNOWN_TRANSFORM", metric="mean_squares")
        evaluation = result["landmark_evaluation"]
        output["cases"].append({"name": name, "native_dimensions": list(fixed.shape), "moving_dimensions": list(moving.shape),
                                "fixed_voxel_to_ras_mm": fixed_contract["affine_voxel_to_world"],
                                "moving_voxel_to_ras_mm": moving_contract["affine_voxel_to_world"],
                                "known_moving_to_fixed_ras_mm": known.tolist(), "landmarks": landmarks, "registration": result,
                                "engineering_threshold_passed": evaluation["after_mean_mm"] <= 1 and evaluation["after_max_mm"] <= 2})
    output["all_engineering_thresholds_passed"] = all(case["engineering_threshold_passed"] for case in output["cases"])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(output, indent=2, allow_nan=False) + "\n"
    with args.output.open("x", encoding="utf-8") as handle:
        handle.write(serialized)
    print(json.dumps({"artifact": str(args.output), "synthetic_only": True, "passed": output["all_engineering_thresholds_passed"], "cases": [{"name": case["name"], "mean_TRE_mm": case["registration"]["landmark_evaluation"]["after_mean_mm"], "max_TRE_mm": case["registration"]["landmark_evaluation"]["after_max_mm"], "seconds": case["registration"]["elapsed_seconds"]} for case in output["cases"]]}))
    return 0 if output["all_engineering_thresholds_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
