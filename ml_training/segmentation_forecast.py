"""Backtest an unchanged binary segmentation on later, observed development visits.

python -m ml_training.segmentation_forecast --synthetic
python -m ml_training.segmentation_forecast --registered-development

The second command uses only the independently registered manifest and dataset
root. Neither path trains a model, opens a sealed partition or exports a mask.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import nibabel as nib
import numpy as np
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from backend.app.services.resource_rights import gate_file
from scripts.open_resource_audit import VERIFIED_OPEN_REUSE, build_audit

ROOT = Path(__file__).resolve().parents[1]
Token = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_.:-]+$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
MAX_VOXELS = 128 * 1024**2


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class UnscorablePair(ValueError):
    """A public reason code for an individual pair that stays in the denominator."""


class Exam(Strict):
    examination_id: Token
    patient_group: Token
    acquired_at: AwareDatetime
    mask_available_at: AwareDatetime
    modality: Literal["CT", "MRI"]
    region: Token
    label: Token
    acquisition_protocol: Token
    frame_id: Token
    scan_sha256: Digest
    annotation_source_sha256: Digest
    mask_path: str
    mask_sha256: Digest
    annotation_kind: Literal["REVIEWED_MANUAL_OBSERVATION"]


class Pair(Strict):
    index: Exam
    followup: Exam | None


class Protocol(Strict):
    schema_version: Literal["medtwin.segmentation-persistence.v1"]
    dataset_id: Token
    version: Token
    region: Token
    label: Token
    modality: Literal["CT", "MRI"]
    acquisition_protocol: Token
    evaluation_start: AwareDatetime
    horizon_days: Annotated[int, Field(strict=True, ge=1, le=3650)]
    tolerance_days: Annotated[int, Field(strict=True, ge=0, le=365)]
    maximum_index_age_days: Annotated[int, Field(strict=True, ge=0, le=365)]
    # These groups are reserved for fitting/selection/calibration or sealed evaluation.
    excluded_patient_groups: list[Token]
    development_pairs: list[Pair] = Field(min_length=1, max_length=2000)


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _within(root: Path, name: str) -> Path:
    path = (root / name).resolve(strict=True)
    if not path.is_relative_to(root.resolve(strict=True)) or not path.is_file():
        raise UnscorablePair("FILE_OUTSIDE_DATASET_ROOT")
    return path


def _verified_json(root: Path, reference: dict) -> tuple[bytes, str]:
    path = _within(root, reference["path"])
    if path.stat().st_size > 8 * 1024**2:
        raise ValueError("REVIEWED_FILE_TOO_LARGE")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != reference["sha256"]:
        raise ValueError("FROZEN_MANIFEST_OR_EVIDENCE_HASH_MISMATCH")
    return raw, digest


def _mask(exam: Exam, root: Path):
    path = _within(root, exam.mask_path)
    if not path.name.lower().endswith((".nii.gz", ".nii")) or _digest(path) != exam.mask_sha256:
        raise UnscorablePair("MASK_FILE_OR_HASH_MISMATCH")
    image = nib.load(path)
    if not isinstance(image, (nib.Nifti1Image, nib.Nifti2Image)):
        raise UnscorablePair("SINGLE_FILE_NIFTI_REQUIRED")
    if len(image.shape) != 3 or min(image.shape) < 2 or np.prod(image.shape, dtype=object) > MAX_VOXELS:
        raise UnscorablePair("MASK_GRID_OUT_OF_BOUNDS")
    if image.get_data_dtype() != np.uint8 or (image.dataobj.slope, image.dataobj.inter) != (1.0, 0.0):
        raise UnscorablePair("UNSCALED_UINT8_BINARY_MASK_REQUIRED")
    sform, s_code = image.get_sform(coded=True)
    qform, q_code = image.get_qform(coded=True)
    if image.header.get_xyzt_units()[0] != "mm" or 1 not in (s_code, q_code):
        raise UnscorablePair("CODED_MILLIMETRE_GRID_REQUIRED")
    if s_code and q_code and not np.allclose(sform, qform, rtol=0, atol=1e-4):
        raise UnscorablePair("CONFLICTING_CODED_GRIDS")
    affine = image.affine
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    if not np.isfinite(affine).all() or np.any(spacing <= 0):
        raise UnscorablePair("INVALID_GRID")
    directions = affine[:3, :3] / spacing
    if (not np.allclose(directions.T @ directions, np.eye(3), rtol=0, atol=1e-5)
            or not np.allclose(spacing, image.header.get_zooms()[:3], rtol=1e-4, atol=1e-5)):
        raise UnscorablePair("INCONSISTENT_GRID_SPACING_OR_ORIENTATION")
    values = np.asanyarray(image.dataobj)
    if values.max() > 1:
        raise UnscorablePair("BINARY_LABEL_REQUIRED")
    return values, affine


def _score(pair: Pair, protocol: Protocol, root: Path) -> dict:
    index, outcome = pair.index, pair.followup
    if outcome is None:
        raise UnscorablePair("NO_OBSERVED_FOLLOWUP")
    scope = (protocol.modality, protocol.region, protocol.label, protocol.acquisition_protocol)
    if any((e.modality, e.region, e.label, e.acquisition_protocol) != scope for e in (index, outcome)):
        raise UnscorablePair("ACQUISITION_OR_LABEL_MISMATCH")
    if index.frame_id != outcome.frame_id:
        raise UnscorablePair("COMMON_FRAME_REQUIRED")
    # The forecast can first be made when the index annotation is available.
    origin = index.mask_available_at
    if (origin - index.acquired_at).total_seconds() > protocol.maximum_index_age_days * 86400:
        raise UnscorablePair("STALE_INDEX_MASK_AT_ORIGIN")
    horizon = (outcome.acquired_at - origin).total_seconds() / 86400
    if abs(horizon - protocol.horizon_days) > protocol.tolerance_days:
        raise UnscorablePair("OUTCOME_OUTSIDE_FROZEN_HORIZON")
    prediction, affine = _mask(index, root)
    reference, other_affine = _mask(outcome, root)
    if prediction.shape != reference.shape or not np.allclose(affine, other_affine, rtol=0, atol=1e-4):
        raise UnscorablePair("GRID_MISMATCH")
    n_pred, n_ref = int(np.count_nonzero(prediction)), int(np.count_nonzero(reference))
    overlap = int(np.count_nonzero(prediction & reference))
    voxel_ml = abs(float(np.linalg.det(affine[:3, :3]))) / 1000
    return {"actual_horizon_days": horizon, "index_mask_sha256": index.mask_sha256,
            "followup_mask_sha256": outcome.mask_sha256, "index_scan_sha256": index.scan_sha256,
            "followup_scan_sha256": outcome.scan_sha256, "index_mask_volume_ml": n_pred * voxel_ml,
            "observed_followup_volume_ml": n_ref * voxel_ml, "absolute_volume_error_ml": abs(n_ref - n_pred) * voxel_ml,
            "both_absent": n_pred == n_ref == 0,
            "dice": 2 * overlap / (n_pred + n_ref) if n_pred + n_ref else None}


def _mean_interval(values: list[float]) -> list[float] | None:
    # Each patient contributes at most one pair. This estimates cohort-mean uncertainty.
    if len(values) < 20:
        return None
    rng = np.random.default_rng(42)
    data = np.asarray(values)
    means = [rng.choice(data, size=len(data)).mean() for _ in range(1000)]
    return np.quantile(means, [.025, .975]).tolist()


def _evaluate(protocol: Protocol, root: Path, *, synthetic: bool) -> dict:
    if protocol.tolerance_days >= protocol.horizon_days:
        raise ValueError("TOLERANCE_MUST_BE_SMALLER_THAN_HORIZON")
    groups = set(protocol.excluded_patient_groups)
    seen_exams, seen_scans = set(), set()
    mask_files = set()
    # Validate the complete roster before the first mask read. Each group contributes one pair.
    for pair in protocol.development_pairs:
        outcome = pair.followup
        if pair.index.patient_group in groups or (outcome and pair.index.patient_group != outcome.patient_group):
            raise ValueError("PATIENT_LINKAGE_OR_PARTITION_OVERLAP")
        groups.add(pair.index.patient_group)
        origin = pair.index.mask_available_at
        if origin < protocol.evaluation_start or (outcome and origin >= outcome.acquired_at):
            raise ValueError("CHRONOLOGICAL_HOLDOUT_REQUIRED")
        exams = (pair.index, outcome) if outcome else (pair.index,)
        for exam in exams:
            if exam.examination_id in seen_exams or exam.scan_sha256 in seen_scans:
                raise ValueError("DUPLICATE_EXAM_OR_SCAN")
            if exam.scan_sha256 != exam.annotation_source_sha256 or exam.mask_available_at < exam.acquired_at:
                raise ValueError("ANNOTATION_SOURCE_OR_TIME_INVALID")
            seen_exams.add(exam.examination_id)
            seen_scans.add(exam.scan_sha256)
    # A relabelled path, symlink or hardlink cannot serve as an independent observation.
    for pair in protocol.development_pairs:
        for exam in (pair.index, pair.followup):
            if exam is None:
                continue
            try:
                stat = _within(root, exam.mask_path).stat()
            except (OSError, UnscorablePair):
                continue  # The pair still receives an explicit unreadable-file disposition below.
            identity = (stat.st_dev, stat.st_ino)
            if not stat.st_ino or identity in mask_files:
                raise ValueError("MASK_FILE_IDENTITY_UNAVAILABLE_OR_REUSED")
            mask_files.add(identity)
    scored, refused = [], []
    for number, pair in enumerate(protocol.development_pairs):
        try:
            scored.append({"pair": number, **_score(pair, protocol, root)})
        except UnscorablePair as exc:
            refused.append({"pair": number, "reason": str(exc)})
        except (ValueError, OSError, EOFError, nib.filebasedimages.ImageFileError):
            refused.append({"pair": number, "reason": "MASK_UNREADABLE"})
    dice = [row["dice"] for row in scored if row["dice"] is not None]
    absolute_errors = [r["absolute_volume_error_ml"] for r in scored]
    return {"schema_version": "medtwin.segmentation-persistence-result.v1",
            "evidence_kind": "SYNTHETIC_SOFTWARE_TEST" if synthetic else "REGISTERED_DEVELOPMENT_BACKTEST",
            "status": "SCORED" if scored else "NO_SCORABLE_PAIRS", "evaluator_sha256": _digest(Path(__file__)),
            "baseline": "UNCHANGED_INDEX_MASK_ON_SAME_GRID", "dataset_id": protocol.dataset_id,
            "dataset_version": protocol.version, "acquisition_protocol": protocol.acquisition_protocol,
            "modality": protocol.modality, "region": protocol.region, "label": protocol.label,
            "horizon_days": protocol.horizon_days, "tolerance_days": protocol.tolerance_days,
            "maximum_index_age_days": protocol.maximum_index_age_days,
            "planned_patients": len(protocol.development_pairs), "scored_patients": len(scored),
            "dice_denominator": len(dice), "both_absent": sum(row["both_absent"] for row in scored),
            "mean_dice": float(np.mean(dice)) if dice else None,
            "volume_mae_ml": float(np.mean(absolute_errors)) if absolute_errors else None,
            "cohort_mean_intervals_95": {"method": "PATIENT_PERCENTILE_BOOTSTRAP", "minimum_patients": 20,
                                         "resamples": 1000, "seed": 42, "dice": _mean_interval(dice),
                                         "volume_mae_ml": _mean_interval(absolute_errors)},
            "scored": scored, "refusals": refused, "clinical_activation": False,
            "live_forecast_eligible": False, "registration_validated": False,
            "scan_identity_basis": "DECLARED_SCAN_HASH_BOUND_TO_ANNOTATION",
            "prediction_interval_status": "NO_CALIBRATION_COHORT"}


def _review_values(protocol: Protocol) -> dict:
    exams = [exam for pair in protocol.development_pairs for exam in (pair.index, pair.followup) if exam]
    return {
        "patient_linkage_evidence": {e.examination_id: [e.scan_sha256, e.patient_group] for e in exams},
        "examination_date_evidence": {e.examination_id: [e.scan_sha256, e.acquired_at.isoformat()] for e in exams},
        "annotation_review_evidence": {e.examination_id: [e.annotation_source_sha256, e.mask_sha256,
                                       e.mask_available_at.isoformat(), e.modality, e.acquisition_protocol,
                                       e.frame_id, e.region, e.label, e.annotation_kind] for e in exams},
        "development_split_evidence": {"planned": [p.index.patient_group for p in protocol.development_pairs],
                                       "excluded": protocol.excluded_patient_groups},
    }


def _check_reviews(registry: dict, record: dict, protocol: Protocol, root: Path, digest: str) -> None:
    for dimension, expected in _review_values(protocol).items():
        reference = (record if dimension == "development_split_evidence" else registry).get(dimension)
        if not isinstance(reference, dict) or not reference.get("path") or not reference.get("sha256"):
            raise PermissionError("LONGITUDINAL_REVIEW_REFERENCE_REQUIRED")
        raw, _ = _verified_json(root, reference)
        review = json.loads(raw)
        if (not isinstance(review, dict) or not isinstance(review.get("reviewed_values"), dict)
                or review.get("schema_version") != "medtwin.longitudinal-development-review.v1"
                or review.get("manifest_sha256") != digest or review.get("dataset_id") != protocol.dataset_id
                or review.get("dataset_version") != protocol.version
                or not all(isinstance(review.get(k), str) and review[k].strip() for k in ("prepared_by", "reviewed_by"))
                or review["prepared_by"].strip().casefold() == review["reviewed_by"].strip().casefold()
                or review["reviewed_values"].get(dimension) != expected):
            raise PermissionError("LONGITUDINAL_REVIEW_SCOPE_OR_VALUES_MISMATCH")


def registered_development() -> dict:
    registry = json.loads((ROOT / "model_registry/longitudinal_dataset.json").read_text(encoding="utf-8"))
    record = registry.get("segmentation_persistence_development")
    if (registry.get("status") != "VERIFIED_FOR_DEVELOPMENT_EVALUATION" or not isinstance(record, dict)
            or record.get("status") != "APPROVED_DEVELOPMENT_EVALUATION"):
        raise PermissionError("NO_APPROVED_LONGITUDINAL_DEVELOPMENT_COHORT")
    dataset_id = record["dataset_id"]
    resources = record["rights_resources"]
    expected = {f"{dataset_id}:dataset", f"{dataset_id}:annotations"}
    if {r["resource_id"] for r in resources} != expected or len(resources) != 2:
        raise PermissionError("DATASET_AND_ANNOTATION_SCOPE_MISMATCH")
    if not any(row["resource_id"] == dataset_id and row["verification_status"] == VERIFIED_OPEN_REUSE
               for row in build_audit(ROOT)["datasets"]):
        raise PermissionError("PUBLISHER_OPEN_LICENCE_EVIDENCE_REQUIRED")
    for operation in ("research", "commercial", "redistribution"):
        rights = gate_file(ROOT / "rights_registry/resources.json", resources, operation, ROOT,
                           required_types=("dataset", "annotations"))
        if not rights["allowed"]:
            raise PermissionError("DATASET_AND_ANNOTATION_RIGHTS_REQUIRED")
    root = Path(registry["absolute_dataset_path"])
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("VERIFIED_ABSOLUTE_DATASET_ROOT_REQUIRED")
    raw, digest = _verified_json(root, {"path": record["manifest_path"], "sha256": record["manifest_sha256"]})
    protocol = Protocol.model_validate_json(raw)
    if (record["dataset_id"], record["dataset_version"]) != (protocol.dataset_id, protocol.version):
        raise ValueError("REGISTERED_DATASET_IDENTITY_MISMATCH")
    _check_reviews(registry, record, protocol, root, digest)
    return {**_evaluate(protocol, root, synthetic=False), "manifest_sha256": digest}


def _synthetic(root: Path) -> Protocol:
    exams = []
    for number, day in enumerate((1, 8)):
        array = np.zeros((5, 5, 5), np.uint8)
        array[1 + number:3 + number, 1, 1] = 1
        image = nib.Nifti1Image(array, np.diag([2., 3., 4., 1.]))
        image.set_sform(image.affine, code="scanner")
        image.header.set_xyzt_units("mm")
        path = root / f"fixture-{number}.nii"
        nib.save(image, path)
        scan = hashlib.sha256(f"fictional-acquisition-{number}".encode()).hexdigest()
        timestamp = f"2025-01-{day:02}T12:00:00Z"
        exams.append(Exam(examination_id=f"fixture-{number}", patient_group="fixture-group", acquired_at=timestamp,
                          mask_available_at=timestamp, modality="MRI", region="fixture-region", label="fixture-label",
                          acquisition_protocol="fixture-sequence", frame_id="fixture-frame", scan_sha256=scan,
                          annotation_source_sha256=scan, mask_path=path.name, mask_sha256=_digest(path),
                          annotation_kind="REVIEWED_MANUAL_OBSERVATION"))
    return Protocol(schema_version="medtwin.segmentation-persistence.v1", dataset_id="original-synthetic-fixture",
                    version="1", region="fixture-region", label="fixture-label", modality="MRI",
                    acquisition_protocol="fixture-sequence",
                    evaluation_start=datetime.fromisoformat("2025-01-01T00:00:00+00:00"),
                    horizon_days=7, tolerance_days=0, maximum_index_age_days=1, excluded_patient_groups=[],
                    development_pairs=[Pair(index=exams[0], followup=exams[1])])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--registered-development", action="store_true")
    mode.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()
    if args.synthetic:
        with TemporaryDirectory(prefix="medtwin-forecast-fixture-") as folder:
            result = _evaluate(_synthetic(Path(folder)), Path(folder), synthetic=True)
    else:
        try:
            result = registered_development()
        except (ValidationError, KeyError, TypeError, OSError, ValueError) as exc:
            # Pydantic and filesystem errors can include full patient values or local paths.
            code = str(exc)
            if not isinstance(exc, (ValidationError, KeyError)) and code.isupper() and code.replace("_", "").isalpha():
                raise SystemExit(code) from None
            raise SystemExit("LONGITUDINAL_DEVELOPMENT_INPUT_INVALID_OR_UNREADABLE") from None
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
