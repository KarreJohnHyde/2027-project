"""
Anatomical Registration and L1/L2/L3 Representation Gate for MedTwin.
Implements Equations 11-12, Fig. 4, and Algorithm 1 (Lines 19-22) of the IEEE manuscript.

ANATOMICAL REPRESENTATION LEVELS:
- L1 (Generic): Displays reference anatomical mesh without claiming patient-specific correspondence.
- L2 (Finding-associated): Requires real independent source/atlas evidence in addition to:
    1. Valid coordinate frames and projection metadata.
    2. Validated rigid transform T_{A <- M} = [R, t].
    3. Non-empty held-out landmark set Q disjoint from fitting set.
    4. Held-out Target Registration Error (TRE) <= tau_TRE.
- L3 (Patient-specific): Reserved for future work requiring volumetric CT/MRI reconstruction.

CURRENT BEHAVIOUR: every path in this module returns L1. The L2 conditions above are the definition, not a capability
this deployment has: no independently annotated landmark source is verified, so even a passing held-out TRE is
reported as coordinate mathematics only ("registration_quality_passed") and never assigns a region.
"""

from typing import Dict, Any, List, Optional, Tuple
import numpy as np

from app.config import TAU_TRE_THRESHOLD_DEFAULT
from app.models.entities import RepresentationLevel


def fit_rigid_transform_arun(
    source_pts: np.ndarray,
    target_pts: np.ndarray
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Computes closed-form least-squares rigid transform (R*, t*) using Arun's SVD method.
    source_pts (M): shape (N, 3)
    target_pts (A): shape (N, 3)
    """
    if len(source_pts) < 3 or len(target_pts) < 3 or len(source_pts) != len(target_pts):
        raise ValueError("At least 3 non-collinear point correspondences are required for 3D rigid registration.")

    centroid_source = np.mean(source_pts, axis=0)
    centroid_target = np.mean(target_pts, axis=0)

    # Shifted coordinates
    p = source_pts - centroid_source
    q = target_pts - centroid_target

    # Covariance matrix H
    H = np.dot(p.T, q)

    # SVD decomposition: H = U S V^T
    U, S, Vt = np.linalg.svd(H)
    R = np.dot(Vt.T, U.T)

    # Reflection check (ensure det(R) == +1 in SO(3))
    if np.linalg.det(R) < 0:
        Vt[2, :] *= -1
        R = np.dot(Vt.T, U.T)

    t = centroid_target - np.dot(R, centroid_source)
    return R, t


def compute_target_registration_error(
    R: np.ndarray,
    t: np.ndarray,
    held_out_source: np.ndarray,
    held_out_target: np.ndarray
) -> Tuple[float, float]:
    """
    Evaluates held-out Target Registration Error (TRE) (Eq. 12a and 12b).
    Returns: (mean_tre_mm, rms_tre_mm)
    """
    if len(held_out_source) == 0:
        raise ValueError("Held-out landmark set Q is empty. Cannot evaluate out-of-sample TRE.")

    transformed_pts = (np.dot(R, held_out_source.T)).T + t
    errors = np.linalg.norm(transformed_pts - held_out_target, axis=1)

    mean_tre = float(np.mean(errors))
    rms_tre = float(np.sqrt(np.mean(errors ** 2)))
    return mean_tre, rms_tre


def evaluate_registration_gate(
    landmarks_source: List[List[float]],
    landmarks_target: List[List[float]],
    tau_tre: float = TAU_TRE_THRESHOLD_DEFAULT,
    held_out_ratio: float = 0.33,
    *,
    requested_region: Optional[str] = None,
    evidence_manifest_id: Optional[str] = None,
    landmarks_are_independently_held_out: bool = False,
    held_out_count: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Evaluates coordinate mathematics while keeping patient-to-atlas mapping L1.
    No real independent registration references are verified, so a low TRE cannot
    grant L2/L3 or place a patient finding on an anatomical region.
    """
    src = np.array(landmarks_source, dtype=float)
    tgt = np.array(landmarks_target, dtype=float)

    # Check 1: Non-empty point sets with sufficient points
    total_pts = len(src)
    if total_pts < 4 or len(tgt) != total_pts:
        return {
            "passed_gate": False,
            "representation_level": RepresentationLevel.L1_GENERIC.value,
            "assigned_region": None,
            "tre_error": None,
            "tre_threshold": tau_tre,
            "held_out_count": 0,
            "transform_matrix": None,
            "mapping_status": "MAPPING_UNSUPPORTED: Insufficient landmark correspondences (< 4 pairs).",
            "explanatory_reason": "Held-out landmark verification requires at least 4 registered anatomical landmarks."
        }

    # Partition into fitting set and held-out evaluation set Q (the last points). A reviewed
    # manifest declares its held-out landmarks, so their number is given rather than derived.
    num_held_out = held_out_count if held_out_count else max(1, int(round(total_pts * held_out_ratio)))
    fit_src = src[:-num_held_out]
    fit_tgt = tgt[:-num_held_out]
    q_src = src[-num_held_out:]
    q_tgt = tgt[-num_held_out:]

    from app.services.landmark_integrity import validate_partitions
    try:
        if not np.isfinite(tau_tre) or tau_tre <= 0:
            raise ValueError("POSITIVE_FINITE_TRE_THRESHOLD_REQUIRED")
        validate_partitions(fit_src, fit_tgt, q_src, q_tgt)
    except ValueError as exc:
        return {"passed_gate": False, "registration_quality_passed": False,
                "representation_level": RepresentationLevel.L1_GENERIC.value, "assigned_region": None,
                "tre_error": None, "tre_threshold": tau_tre, "held_out_count": 0, "transform_matrix": None,
                "mapping_status": f"MAPPING_UNSUPPORTED: {exc}", "explanatory_reason": "Independent, finite and nondegenerate landmark partitions are required."}

    if len(fit_src) < 3:
        return {
            "passed_gate": False,
            "representation_level": RepresentationLevel.L1_GENERIC.value,
            "assigned_region": None,
            "tre_error": None,
            "tre_threshold": tau_tre,
            "held_out_count": 0,
            "transform_matrix": None,
            "mapping_status": "MAPPING_UNSUPPORTED: Insufficient fitting landmarks.",
            "explanatory_reason": "Fitting set requires at least 3 point correspondences."
        }

    # Fit transform T using Arun's method
    try:
        R, t = fit_rigid_transform_arun(fit_src, fit_tgt)
        if not np.isfinite(R).all() or not np.isfinite(t).all():
            raise ValueError("NONFINITE_REGISTRATION_TRANSFORM")
        mean_tre, rms_tre = compute_target_registration_error(R, t, q_src, q_tgt)
        if not np.isfinite(mean_tre) or not np.isfinite(rms_tre):
            raise ValueError("NONFINITE_REGISTRATION_ERROR")
    except Exception as e:
        return {
            "passed_gate": False,
            "representation_level": RepresentationLevel.L1_GENERIC.value,
            "assigned_region": None,
            "tre_error": None,
            "tre_threshold": tau_tre,
            "held_out_count": len(q_src),
            "transform_matrix": None,
            "mapping_status": f"MAPPING_UNSUPPORTED: Transform calculation failed: {str(e)}",
            "explanatory_reason": "Numerical singularity or coplanar degeneracy during registration."
        }

    # Build 4x4 homogeneous transformation matrix
    T_matrix = np.eye(4)
    T_matrix[:3, :3] = R
    T_matrix[:3, 3] = t

    # Gate decision (line 20 of Algorithm 1):
    # Does held-out TRE <= tau_tre?
    registration_quality_passed = mean_tre <= tau_tre
    errors = np.linalg.norm((R @ q_src.T).T + t - q_tgt, axis=1)
    # Same-transform arithmetic round trip only, not an independently estimated
    # inverse registration or an accuracy measurement on real anatomy.
    inverse_points = (R.T @ (((R @ q_src.T).T + t) - t).T).T
    mathematics = {"tre_rms":round(rms_tre,3),"tre_median":round(float(np.median(errors)),3),
                   "tre_p95":round(float(np.quantile(errors,0.95)),3),
                   "outlier_fraction":round(float(np.mean(errors>tau_tre)),6),
                   "numerical_round_trip_error":round(float(np.max(np.linalg.norm(inverse_points-q_src,axis=1))),9),
                   "independent_reference_status":"UNVALIDATED", "mathematics_only":True,
                   "tre_unit_status":"DECLARED_MM_NOT_SOURCE_VERIFIED"}
    # Manifest identity and reviewer approval record what was declared. They do
    # not establish real source geometry or independent clinical registration.
    from app.services.registration_authority import REASON, NOTICE
    if registration_quality_passed:
        return {
            **mathematics,
            "passed_gate": False,
            "registration_quality_passed": True,
            "representation_level": RepresentationLevel.L1_GENERIC.value,
            "assigned_region": None,
            "tre_error": round(mean_tre, 3),
            "tre_rms": round(rms_tre, 3),
            "tre_threshold": tau_tre,
            "held_out_count": len(q_src),
            "transform_matrix": T_matrix.tolist(),
            "mapping_status": f"MAPPING_UNSUPPORTED: {REASON}; coordinate-fit mathematics passed only.",
            "explanatory_reason": NOTICE,
        }
    else:
        return {
            **mathematics,
            "passed_gate": False,
            "registration_quality_passed": False,
            "representation_level": RepresentationLevel.L1_GENERIC.value,
            "assigned_region": None,
            "tre_error": round(mean_tre, 3),
            "tre_rms": round(rms_tre, 3),
            "tre_threshold": tau_tre,
            "held_out_count": len(q_src),
            "transform_matrix": T_matrix.tolist(),
            "mapping_status": f"MAPPING_UNSUPPORTED: Held-out TRE ({mean_tre:.2f} mm) exceeds threshold ({tau_tre:.2f} mm).",
            "explanatory_reason": "Held-out registration error exceeded accuracy limits. Region label rejected to protect evidence integrity."
        }
