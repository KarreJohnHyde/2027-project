"""Private immutable annotation snapshots, separate from training authorization and original evidence."""
from __future__ import annotations
import hashlib
import json
from sqlalchemy.orm import Session
from app.models.entities import Finding, HumanReview, ReferenceAnnotation, UploadedFile
from app.services.evidence_synthesis import eligible_upload


def snapshot(case_id: int, db: Session) -> dict:
    uploads = {u.id: u for u in db.query(UploadedFile).filter(UploadedFile.case_id == case_id).all() if eligible_upload(u, case_id)}
    reviews = db.query(HumanReview).join(Finding).filter(Finding.case_id == case_id).order_by(HumanReview.id).limit(1001).all()
    annotations = db.query(ReferenceAnnotation).filter(ReferenceAnnotation.case_id == case_id).order_by(ReferenceAnnotation.id).limit(1001).all()
    if len(reviews) > 1000 or len(annotations) > 1000: raise ValueError("SNAPSHOT_TOO_LARGE_PARTITION_REQUIRED")
    corrections, states = [], {"approved": 0, "rejected": 0, "pending": 0}
    for review in reviews:
        finding = review.finding
        if finding.inference_run is None or finding.inference_run.file_id not in uploads or not review.correction_payload: continue
        decision = review.decision
        state = "pending" if decision is None else "approved" if decision.decision == "APPROVED" else "rejected"
        # An old/corrupt self-decision never becomes an adjudicated training label.
        independent = decision is not None and review.reviewer_id is not None and decision.decided_by_id is not None and decision.decided_by_id != review.reviewer_id
        states[state] += 1
        corrections.append({"review_id": review.id, "finding_id": finding.id, "source_sha256": uploads[finding.inference_run.file_id].file_hash,
                            "model_version": finding.inference_run.model_version, "preprocessing_version": finding.inference_run.preprocessing_version,
                            "decision_id": decision.id if decision else None, "decision": state.upper(), "independent_decision": independent,
                            "original_output_preserved": review.original_output_preserved,
                            "annotation_version": review.id, "correction": review.correction_payload,
                            "adjudicated_correction": state == "approved" and independent and review.original_output_preserved and review.review_status == "MODIFIED"})
    masks = [{"annotation_id": a.id, "annotation_version": a.id, "source_sha256": uploads[a.file_id].file_hash,
              "mask_sha256": a.mask_sha256, "class_name": a.class_name, "kind": a.kind,
              "source": a.source, "derived_from_run_id": a.derived_from_run_id, "slice_index": a.slice_index,
              "rle": a.rle, "image_size": a.image_size, "review_status": "INDEPENDENT_ADJUDICATION_REQUIRED",
              "independent_ground_truth": False if a.derived_from_run_id else "NOT_VERIFIED"}
             for a in annotations if a.file_id in uploads]
    content = {"schema_version": "medtwin.annotation-snapshot.v1", "case_id": case_id,
               "sources": [{"upload_id": u.id, "sha256": u.file_hash} for u in sorted(uploads.values(), key=lambda u: u.id)],
               "corrections": corrections, "mask_annotations": masks, "review_counts": states,
               "annotation_effort_seconds": None, "reviewer_agreement": None,
               "training_eligible": False, "training_blockers": ["SOURCE_DATA_RIGHTS_REVIEW_REQUIRED", "DEIDENTIFICATION_REVIEW_REQUIRED", "FROZEN_PATIENT_SPLITS_REQUIRED"],
               "notice": "Private versioned review export. Corrected model masks are not independent ground truth. Original evidence is unchanged. This export does not authorize training or redistribution."}
    digest = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {"snapshot_sha256": digest, "snapshot": content}
