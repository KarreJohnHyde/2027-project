"""Metadata-only longitudinal intake controls; synthetic success never activates a cohort."""
from datetime import datetime, timezone
import hashlib
from typing import Annotated, Literal
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.landmark_integrity import validate_partitions
from app.services.universal_geometry import validate_affine

Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Annotation(Strict):
    annotation_sha256: SHA
    source_sha256: SHA
    target_examination_id: Token
    target_source_sha256: SHA
    author_id: Token
    reviewer_id: Token
    reviewed: bool
    fit_source: list[tuple[float, float, float]] = Field(min_length=3, max_length=200)
    fit_target: list[tuple[float, float, float]] = Field(min_length=3, max_length=200)
    held_source: list[tuple[float, float, float]] = Field(min_length=1, max_length=100)
    held_target: list[tuple[float, float, float]] = Field(min_length=1, max_length=100)


class Examination(Strict):
    examination_id: Token
    patient_link_id: Token
    identity_confirmed: bool
    observed_at: datetime
    source_sha256: SHA
    modality: Literal["CT", "MRI"]
    anatomical_region: Token
    coordinate_frame: Literal["RAS_MM", "LPS_MM"]
    dimensions_xyz: tuple[int, int, int]
    affine_voxel_to_world_mm: list[list[float]]
    annotation: Annotation | None = None

    @field_validator("observed_at")
    @classmethod
    def timezone_required(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("TIMEZONE_REQUIRED")
        return value.astimezone(timezone.utc)


class Patient(Strict):
    patient_id: Token
    split: Literal["train", "validation", "test"]
    examinations: list[Examination] = Field(min_length=2, max_length=100)


class Intake(Strict):
    schema_version: Literal["medtwin.longitudinal-intake.v1"]
    evidence_kind: Literal["SYNTHETIC_SOFTWARE_TEST", "DECLARED_DEIDENTIFIED_RESEARCH"]
    dataset_id: Token
    provenance_reference: str = Field(min_length=1, max_length=512)
    licence_reference: str = Field(min_length=1, max_length=512)
    permitted_usage_scope: Literal["SYNTHETIC_TEST_ONLY", "RESEARCH_ONLY", "RESEARCH_TRAINING"]
    patients: list[Patient] = Field(min_length=1, max_length=1000)


def readiness():
    return {
        "status": "LONGITUDINAL_DATASET_UNAVAILABLE", "training_authorized": False,
        "learned_forecasting_available": False, "patient_specific_mapping_activated": False,
        "generic_l1_visualization_preserved": True,
        "requirements": ["Documented dataset provenance", "Verified licence and permitted usage scope",
                         "Confirmed patient-level linkage", "Verified examination dates",
                         "Reviewed source-bound annotations and valid scan geometry",
                         "Independent patient-level held-out evaluation"],
        "notice": "Metadata preflight and synthetic controls are available. An eligible longitudinal cohort has not been verified.",
    }


def preflight(manifest: Intake):
    if sum(len(p.examinations) for p in manifest.patients) > 10000:
        raise ValueError("EXAMINATION_BUDGET_EXCEEDED")
    issues = []
    patients, sources, examination_ids = set(), {}, set()
    count = 0
    for patient in manifest.patients:
        prefix = patient.patient_id
        if prefix in patients:
            issues.append({"patient_id": prefix, "code": "PATIENT_SPLIT_LEAKAGE_OR_DUPLICATE"})
        patients.add(prefix)
        dates = [exam.observed_at for exam in patient.examinations]
        if dates != sorted(dates) or len(set(dates)) != len(dates):
            issues.append({"patient_id": prefix, "code": "DISTINCT_CHRONOLOGICAL_EXAMINATIONS_REQUIRED"})
        if len({(e.modality, e.anatomical_region) for e in patient.examinations}) != 1:
            issues.append({"patient_id": prefix, "code": "MATCHED_MODALITY_AND_REGION_REQUIRED"})
        for exam in patient.examinations:
            count += 1
            def issue(code):
                issues.append({"patient_id": prefix, "examination_id": exam.examination_id, "code": code})
            if not exam.identity_confirmed or exam.patient_link_id != prefix:
                issue("PATIENT_LINKAGE_UNVERIFIED")
            if exam.examination_id in examination_ids:
                issue("DUPLICATE_EXAMINATION_ID")
            examination_ids.add(exam.examination_id)
            if exam.source_sha256 in sources:
                issue("DUPLICATE_SOURCE_OR_PATIENT_LEAKAGE")
            sources[exam.source_sha256] = prefix
            try:
                affine = validate_affine(exam.affine_voxel_to_world_mm)
                if any(n < 2 or n > 16384 for n in exam.dimensions_xyz):
                    raise ValueError("DIMENSIONS_INVALID")
                direction = affine[:3, :3] / np.linalg.norm(affine[:3, :3], axis=0)
                if not np.allclose(direction.T @ direction, np.eye(3), atol=1e-5):
                    raise ValueError("SHEARED_GRID")
            except ValueError:
                issue("SCAN_GEOMETRY_INVALID")
            annotation = exam.annotation
            if annotation is None:
                issue("INDEPENDENT_ANNOTATION_REQUIRED")
                continue
            if annotation.source_sha256 != exam.source_sha256:
                issue("ANNOTATION_SOURCE_HASH_MISMATCH")
            target = next((e for e in patient.examinations if e.examination_id == annotation.target_examination_id), None)
            if target is None or target.examination_id == exam.examination_id or target.source_sha256 != annotation.target_source_sha256:
                issue("ANNOTATION_TARGET_SOURCE_UNVERIFIED")
            if not annotation.reviewed or annotation.author_id == annotation.reviewer_id:
                issue("INDEPENDENT_ANNOTATION_REVIEW_REQUIRED")
            try:
                validate_partitions(annotation.fit_source, annotation.fit_target, annotation.held_source, annotation.held_target)
                for source_exam, points in [(exam, annotation.fit_source + annotation.held_source),
                                            (target, annotation.fit_target + annotation.held_target)]:
                    if source_exam is None:
                        continue
                    inverse = np.linalg.inv(validate_affine(source_exam.affine_voxel_to_world_mm))
                    for point in points:
                        voxel = (inverse @ [*point, 1])[:3]
                        if np.any(voxel < 0) or np.any(voxel > np.asarray(source_exam.dimensions_xyz) - 1):
                            raise ValueError("ANNOTATION_OUTSIDE_SOURCE")
            except (ValueError, np.linalg.LinAlgError) as exc:
                issue(str(exc))
    if count > 10000:
        raise ValueError("EXAMINATION_BUDGET_EXCEEDED")
    split_complete = {p.split for p in manifest.patients} == {"train", "validation", "test"}
    if not split_complete:
        issues.append({"code": "PATIENT_LEVEL_TRAIN_VALIDATION_TEST_SPLITS_REQUIRED"})
    return {**readiness(), "schema_version": "medtwin.longitudinal-preflight.v1",
            "evidence_kind": manifest.evidence_kind, "dataset_id": manifest.dataset_id,
            "metadata_checks_passed": not issues, "patients": len(patients), "examinations": count,
            "issues": issues, "stored": False, "sources_opened": False,
            "declaration_is_independent_validation": False,
            "notice": "Preflight checks metadata declarations only. No scans, rights, patient identity or expert review are independently verified, and no training or mapping is activated."}


def synthetic_template():
    patients = []
    fit = [[2., 2., 2.], [12., 2., 2.], [2., 12., 2.], [2., 2., 12.]]
    held = [[8., 8., 8.], [10., 9., 6.], [7., 13., 9.]]
    for number, split in enumerate(["train", "validation", "test"]):
        patient = f"SYNTHETIC-PATIENT-{number}"
        exams = [{"examination_id": f"{patient}-EXAM-{i}", "patient_link_id": patient,
                  "identity_confirmed": True, "observed_at": f"2020-0{i+1}-01T12:00:00Z",
                  "source_sha256": hashlib.sha256(f"ORIGINAL_SYNTHETIC_CONTROL:{patient}:{i}".encode()).hexdigest(),
                  "modality": "CT", "anatomical_region": "synthetic_region", "coordinate_frame": "RAS_MM",
                  "dimensions_xyz": [32, 32, 32], "affine_voxel_to_world_mm": np.eye(4).tolist()}
                 for i in range(3)]
        for i, exam in enumerate(exams):
            target = exams[(i+1) % len(exams)]
            exam["annotation"] = {"annotation_sha256": hashlib.sha256(f"SYNTHETIC_ANNOTATION:{patient}:{i}".encode()).hexdigest(),
                "source_sha256": exam["source_sha256"], "target_examination_id": target["examination_id"],
                "target_source_sha256": target["source_sha256"], "author_id": "SYNTHETIC_AUTHOR", "reviewer_id": "SYNTHETIC_REVIEWER",
                "reviewed": True, "fit_source": [p.copy() for p in fit], "fit_target": [p.copy() for p in fit],
                "held_source": [p.copy() for p in held], "held_target": [p.copy() for p in held]}
        patients.append({"patient_id": patient, "split": split, "examinations": exams})
    return {"schema_version": "medtwin.longitudinal-intake.v1", "evidence_kind": "SYNTHETIC_SOFTWARE_TEST",
            "dataset_id": "ORIGINAL_SYNTHETIC_LONGITUDINAL_CONTROL", "provenance_reference": "Generated software fixture; no patient scans",
            "licence_reference": "Original software fixture only; no clinical dataset licence asserted",
            "permitted_usage_scope": "SYNTHETIC_TEST_ONLY", "patients": patients}
