"""Frozen 2-D binary shadow inference, isolated from Findings and clinical serving."""
from datetime import date
import hashlib
import math
from pathlib import Path

from sqlalchemy import update

from app.models.entities import QueuedJob
from app.models.research_lab import ResearchArtifact, ResearchReservation
from app.schemas.research_lab import ShadowPrediction
from app.services import research_lab_core as core, research_lab_experiments as experiments
from app.services.job_queue import handler, JobLeaseLost


def checked_study(db, case_id, request):
    study = core.artifact(db, case_id, request.study_id, "shadow_study")
    experiments.require_approval(db, study)
    if date.today() < date.fromisoformat(study.payload["enrollment_start"]):
        core.fail("SHADOW_ENROLLMENT_NOT_STARTED")
    upload = core.source(db, case_id, request.source_id)
    from app.services import model_inference
    try:
        model = model_inference.get_model(study.payload["model_id"])
    except model_inference.InferenceNotPermitted:
        core.fail("FROZEN_SHADOW_MODEL_NOT_RUNNABLE")
    if not model or model.get("inference_input", "image_2d") != "image_2d" or not model_inference.research_gate(model)["allowed"]:
        core.fail("REGISTERED_ELIGIBLE_2D_SHADOW_MODEL_REQUIRED")
    if model["artifact_bundle"]["checkpoint_sha256"] != study.payload["checkpoint_sha256"]:
        core.fail("FROZEN_SHADOW_CHECKPOINT_CHANGED", 409)
    try:
        model_inference.check_input(model, upload, study.payload["declared_input_type"], db=db)
    except model_inference.InferenceNotPermitted:
        core.fail("SHADOW_INPUT_CONTRACT_NOT_SATISFIED")
    if model.get("requires_clinical_features"):
        core.fail("SHADOW_METADATA_ADAPTER_NOT_SUPPORTED")
    return study, upload, model


@handler("RESEARCH_SHADOW_PREDICTION")
def predict(db, job, context):
    from app.services.job_handlers import _authorized_requester
    from app.services import model_inference, upload_store
    from app.services.auth import PRIVILEGED_ROLES
    from app.models.entities import VerificationStatus
    existing = db.query(ResearchArtifact).filter(ResearchArtifact.case_id == job.case_id,
        ResearchArtifact.kind == "shadow_prediction", ResearchArtifact.result["job_id"].as_integer() == job.id,
        ResearchArtifact.result["job_identity"].as_string() == job.job_identity).first()
    if existing:
        return {"research_artifact_id": existing.id, "clinical_workflow_influence": False}
    actor = _authorized_requester(db, job)
    if actor.role not in PRIVILEGED_ROLES or actor.verification_status != VerificationStatus.VERIFIED:
        core.fail("VERIFIED_RESEARCH_REQUESTER_REQUIRED", 403)
    request = ShadowPrediction.model_validate(job.payload["request"])
    # Older artifacts lack logical job identity. Never adopt them by integer ID
    # or repeat inference when their frozen subject is already reserved.
    reserved = db.query(ResearchReservation.id).filter_by(case_id=job.case_id,
        scope=f"shadow:{request.study_id}",token=core.digest(request.subject)).first()
    if reserved:
        core.fail("SHADOW_SUBJECT_ALREADY_RESERVED_REVIEW_REQUIRED",409)
    study, upload, model = checked_study(db, job.case_id, request)
    original_version = core.source_version(db, job.case_id, upload.id)
    if original_version != job.payload["source_version"]:
        core.fail("SHADOW_SOURCE_CHANGED_WHILE_QUEUED", 409)
    context.progress(10, "Running isolated frozen-checkpoint shadow inference")
    prediction, refusal, ran = None, None, False
    try:
        with upload_store.materialize(Path(upload.file_path)) as raw:
            with raw.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != upload.file_hash:
                    core.fail("SHADOW_SOURCE_BYTES_CHANGED")
        with model_inference.raster_input(model, upload, study.payload["declared_input_type"]) as (path, _):
            model_inference.check_document_photograph(path)
            model_inference.check_distribution(model, path)
            output = model_inference.run_model(model, path)
            ran = True
            if output.get("type") != "classification" or len(output.get("classes", [])) != 2:
                core.fail("BINARY_CLASSIFICATION_SHADOW_ADAPTER_REQUIRED")
            probabilities = {item["class"]: item["probability"] for item in output["classes"]}
            positive = probabilities.get(study.payload["positive_class"])
            if positive is None or not math.isfinite(positive) or not 0 <= positive <= 1:
                core.fail("FROZEN_POSITIVE_CLASS_NOT_IN_MODEL")
            prediction = int(positive >= study.payload["decision_threshold"])
    except model_inference.InferenceNotPermitted:
        refusal = "REGISTERED_MODEL_INPUT_OR_APPLICABILITY_REFUSAL"
    context.progress(95, "Persisting shadow output without clinical findings")
    owned = db.execute(update(QueuedJob).where(QueuedJob.id == job.id, QueuedJob.lease_owner == context.worker_id,
        QueuedJob.job_identity == context.claim.reference.nonce,QueuedJob.execution_token == context.execution_token,
        QueuedJob.attempts == context.attempt_number,
        QueuedJob.status == "RUNNING", QueuedJob.cancel_requested.is_(False)).values(message="Persisting shadow product"))
    if owned.rowcount != 1:
        db.rollback()
        raise JobLeaseLost("Shadow output lease was lost")
    _, current_upload, _ = checked_study(db, job.case_id, request)
    if core.source_version(db, job.case_id, current_upload.id) != original_version:
        core.fail("SHADOW_SOURCE_CHANGED_DURING_INFERENCE", 409)
    result = {"state": "SHADOW_PREDICTION_RECORDED", "job_id": job.id,"job_identity":job.job_identity,
              "rows": [{"subject": request.subject, "subgroup": request.subgroup, "prediction": prediction, "outcome": None, "refused": prediction is None}],
              "forward_passes_executed": ran, "refusal_reason": refusal, "checkpoint_sha256": study.payload["checkpoint_sha256"],
              "clinical_workflow_influence": False, "clinical_findings_created": False, "outcome_state": "PENDING_INDEPENDENT_ADJUDICATION"}
    experiments.reserve(db, job.case_id, f"shadow:{study.id}", request.subject)
    record = core.save(db, job.case_id, actor.id, request, result, [upload.id], [study.id])
    db.commit()
    return {"research_artifact_id": record["id"], "clinical_workflow_influence": False}
