"""Immutable experiment identity and trusted-key offline aggregate exchange."""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from app.models.research_lab import ResearchArtifact, ResearchDecision, ResearchReservation
from app.services import research_lab_core as core


def reserve(db, case_id, scope, token, value=None):
    db.add(ResearchReservation(case_id=case_id, scope=scope, token=core.digest(token), value=value))
    db.flush()


def require_approval(db, row):
    core.require_fresh(db, row)
    decision = db.query(ResearchDecision).filter_by(artifact_id=row.id).first()
    if not decision or decision.decision != "APPROVED" or decision.decided_by_id == row.created_by_id:
        core.fail("INDEPENDENT_PROTOCOL_APPROVAL_REQUIRED", 409)


def experiment_protocol(db, case_id, request):
    parents=[]
    if request.cohort_id:
        from app.services.research_lab_operations import _cohort
        cohort,_=_cohort(db,case_id,request.cohort_id);require_approval(db,cohort)
        if (request.dataset_manifest_sha256,request.split_manifest_sha256)!=(cohort.result["manifest_sha256"],cohort.result["split_manifest_sha256"]):
            core.fail("PROTOCOL_COHORT_OR_PATIENT_SPLIT_MISMATCH")
        parents=[cohort.id]
    if request.selection_metric in {"tumour_dice", "macro_f1"} and request.acceptance_threshold > 1:
        core.fail("FRACTION_METRIC_THRESHOLD_OUT_OF_RANGE")
    return {"state": "FROZEN_EXPERIMENT_PROTOCOL", "protocol_digest": core.digest(request.model_dump()),
            "execution": "EXPLICIT_LOCAL_RUNNER_REQUIRED", "rights_attestation_verified": False,
            "registry_promotion": False, "clinical_activation": False}, [], parents


def experiment_run(db, case_id, request):
    p = core.artifact(db, case_id, request.protocol_id, "experiment_protocol")
    require_approval(db, p)
    if request.split_manifest_sha256 != p.payload["split_manifest_sha256"] or request.preprocessing_sha256 != p.payload["preprocessing_sha256"]:
        core.fail("EXPERIMENT_FROZEN_INPUT_MISMATCH")
    prior = [r for r in core.records(db, case_id) if r.kind == "experiment_run" and r.payload["protocol_id"] == p.id]
    if any(r.payload["partition"] == "test" for r in prior):
        core.fail("TEST_ALREADY_EXPOSED_NEW_DEVELOPMENT_REQUIRES_NEW_HOLDOUT", 409)
    if request.state == "completed" and (request.metric is None or request.checkpoint_sha256 is None):
        core.fail("COMPLETED_EXPERIMENT_REQUIRES_METRIC_AND_CHECKPOINT")
    if request.state != "completed" and (request.metric is not None or not request.failure_reason):
        core.fail("FAILED_OR_CANCELLED_RUN_REQUIRES_REASON_AND_NO_METRIC")
    metric_name = p.payload["selection_metric"]
    if metric_name != "mae" and request.metric is not None and request.metric > 1:
        core.fail("FRACTION_METRIC_OUT_OF_RANGE")
    selected = None
    if request.partition == "test":
        selected_rows = [r for r in prior if r.id in request.parent_ids and r.payload["state"] == "completed" and
                         r.payload["partition"] == "validation" and r.payload["checkpoint_sha256"] == request.checkpoint_sha256]
        if len(selected_rows) != 1:
            core.fail("ONE_FROZEN_VALIDATION_CANDIDATE_REQUIRED")
        selected = selected_rows[0]
        require_approval(db, selected)
        reserve(db, case_id, "test_partition", {"split": p.payload["split_manifest_sha256"], "model": p.payload["model_id"]})
    budget_ok = request.gpu_hours <= p.payload["maximum_gpu_hours"] and request.peak_memory_gb <= p.payload["maximum_memory_gb"]
    metric_ok = request.metric is not None and ((request.metric <= p.payload["acceptance_threshold"]) if metric_name == "mae" else (request.metric >= p.payload["acceptance_threshold"]))
    return {"state": "EXPERIMENT_RECEIPT_RECORDED", "run_state": request.state, "partition": request.partition,
            "metric_name": metric_name, "metric": request.metric, "budget_within_limit": budget_ok,
            "declared_threshold_met": bool(metric_ok and budget_ok and request.state == "completed"),
            "selected_validation_id": selected.id if selected else None, "receipt_independently_verified": False,
            "registry_promotion": False, "clinical_activation": False,
            "notice": "Imported execution receipt. Artifact digests bind declared inputs; local bytes and scientific claims require separate verification."}, [], [p.id]


def network_protocol(db, case_id, request):
    for key in request.site_keys.values():
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key))
    return {"state": "SITE_TRUST_REVIEW_REQUIRED", "site_count": len(request.site_keys),
            "raw_records_exported": False, "transport": "OFFLINE_SIGNED_AGGREGATES"}, [], []


def evaluation_package(db, case_id, network_id):
    network = core.artifact(db, case_id, network_id, "network_protocol")
    require_approval(db, network)
    # No case IDs, patient identifiers, source rows or private evidence are in the package.
    payload = {"schema_version": "medtwin.site-evaluation-package.v1", "network_id": network.id,
               "checkpoint_sha256": network.payload["checkpoint_sha256"],
               "protocol_sha256": network.payload["protocol_sha256"],
               "minimum_cell_size": network.payload["minimum_cell_size"],
               "task": "binary_classification", "aggregation": "confusion_counts_and_refusals",
               "site_ids": sorted(network.payload["site_keys"]), "clinical_activation": False}
    key_file = os.getenv("MEDTWIN_RESEARCH_SIGNING_KEY_FILE", "")
    if not key_file:
        core.fail("RESEARCH_PACKAGE_SIGNING_KEY_NOT_CONFIGURED", 409)
    try:
        path = Path(key_file)
        if not path.is_file() or path.stat().st_size != 32:
            core.fail("RESEARCH_SIGNING_KEY_MUST_BE_32_RAW_BYTES", 503)
        key = Ed25519PrivateKey.from_private_bytes(path.read_bytes())
        signature = key.sign(core.canonical(payload)).hex()
    except (OSError, ValueError):
        core.fail("RESEARCH_SIGNING_KEY_UNAVAILABLE", 503)
    return {"package": payload, "sha256": core.digest(payload), "signature": signature,
            "algorithm": "Ed25519", "trust_notice": "Sites must obtain the coordinator public key through a separate trusted channel."}


def network_result(db, case_id, request):
    a = request.aggregate
    network = core.artifact(db, case_id, a.network_id, "network_protocol")
    require_approval(db, network)
    if a.checkpoint_sha256 != network.payload["checkpoint_sha256"] or a.protocol_sha256 != network.payload["protocol_sha256"]:
        core.fail("NETWORK_CHECKPOINT_OR_PROTOCOL_MISMATCH")
    public_key = network.payload["site_keys"].get(a.site_id)
    if public_key is None:
        core.fail("SITE_NOT_IN_PINNED_TRUST_SET", 403)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(bytes.fromhex(request.signature), core.canonical(a.model_dump()))
    except (InvalidSignature, ValueError):
        core.fail("SITE_SIGNATURE_INVALID", 422)
    counts = [a.true_positive, a.true_negative, a.false_positive, a.false_negative, a.refused]
    minimum = network.payload["minimum_cell_size"]
    if sum(counts) < minimum or any(0 < n < minimum for n in counts):
        core.fail("SMALL_AGGREGATE_CELLS_MUST_NOT_BE_SHARED")
    reserve(db, case_id, f"site:{network.id}", a.site_id)
    n = sum(counts[:4])
    tp, tn, fp, fn, refused = counts
    return {"state": "SIGNED_SITE_AGGREGATE_VERIFIED", "site_id": a.site_id, "signature_verified": True,
            "accepted": n, "refused": refused, "sensitivity": tp/(tp+fn) if tp+fn else None,
            "specificity": tn/(tn+fp) if tn+fp else None, "accuracy": (tp+tn)/n if n else None,
            "aggregate_sha256": core.digest(a.model_dump()), "raw_records_received": False,
            "independent_site_data_verified": False, "clinical_activation": False,
            "notice": "Signature proves the pinned site's key signed these counts. It does not prove data quality, independence or correct model execution."}, [], [network.id]
