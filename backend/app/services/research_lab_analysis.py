"""Transparent research analyses. No serving model or clinical activation is changed."""
from __future__ import annotations

from collections import Counter
from datetime import date
import math

import numpy as np

from app.models.entities import Case, Finding, HumanReview, MedicalMeasurement
from app.models.research_lab import ResearchArtifact, ResearchDecision
from app.services import research_lab_core as core
from app.services.covariate_balance import BalanceInputError, covariate_balance
from app.services.universal_evidence import build_graph


def graph_for(db, case_id):
    graph = build_graph(db.get(Case, case_id), db)
    if graph["truncated"]:
        core.fail("RESEARCH_GRAPH_TRUNCATED", 413)
    return graph


def learning_queue(db, case_id):
    graph = graph_for(db, case_id)
    conflict_nodes = {n for c in graph["conflicts"] for n in c["node_ids"]}
    queue = []
    for f in db.query(Finding).filter_by(case_id=case_id).order_by(Finding.id).limit(501):
        try:
            _, upload = core.finding_source(db, case_id, f.id)
        except Exception as exc:
            from fastapi import HTTPException
            if isinstance(exc, HTTPException):
                continue
            raise
        latest = sorted(f.reviews, key=lambda r: (r.reviewed_at, r.id))[-1:] or [None]
        review = latest[0]
        reasons = []
        if review and review.review_status in {"REJECTED", "MODIFIED", "REQUIRES_FURTHER_WORKUP"}:
            reasons.append("REVIEWED_ERROR_OR_DISAGREEMENT")
        if f"finding:{f.id}" in conflict_nodes or any(f"statement:{s.id}" in conflict_nodes for s in f.report_statements):
            reasons.append("EVIDENCE_DISAGREEMENT")
        if any(s.certainty in {"UNCERTAIN", "HYPOTHETICAL"} for s in f.report_statements):
            reasons.append("QUALIFIED_SOURCE_ASSERTION")
        if f.failure_reason:
            reasons.append("PROCESSING_OR_APPLICABILITY_FAILURE")
        if not review:
            reasons.append("AWAITING_REVIEW")
        if reasons:
            queue.append({"finding_id": f.id, "source_id": upload.id, "label": f.label,
                          "reasons": reasons, "priority": sum({"REVIEWED_ERROR_OR_DISAGREEMENT": 5, "EVIDENCE_DISAGREEMENT": 4,
                          "PROCESSING_OR_APPLICABILITY_FAILURE": 3, "QUALIFIED_SOURCE_ASSERTION": 2, "AWAITING_REVIEW": 1}[r] for r in reasons)})
    return {"items": sorted(queue, key=lambda x: (-x["priority"], x["finding_id"])),
            "priority_semantics": "Deterministic annotation workload ranking, not disease severity or calibrated uncertainty.",
            "training_automatic": False}


def learning_label(db, case_id, request):
    finding, upload = core.finding_source(db, case_id, request.finding_id)
    # A case is a subject group. Never put the same subject into development and holdout,
    # including prior/rejected versions. This cannot prove cross-case subject identity.
    prior = db.query(ResearchArtifact).filter_by(case_id=case_id, kind="learning_label").all()
    if any(p.payload["partition"] != request.partition for p in prior):
        core.fail("SUBJECT_PARTITION_ALREADY_LOCKED", 409)
    return {"finding_id": finding.id, "label": request.label, "partition": request.partition,
            "subject_group": f"case:{case_id}", "source_sha256": upload.file_hash,
            "state": "INDEPENDENT_ADJUDICATION_REQUIRED", "training_eligible": False,
            "holdout_notice": "Partition locking does not establish that a source was previously unexposed."}, [upload.id], []


def learning_dataset(db, case_id, request):
    if len(set(request.label_ids)) != len(request.label_ids):
        core.fail("DUPLICATE_LABEL_IDS")
    labels, findings = [], set()
    for lid in request.label_ids:
        row = core.artifact(db, case_id, lid, "learning_label")
        core.require_fresh(db, row)
        decision = db.query(ResearchDecision).filter_by(artifact_id=lid).first()
        if not decision or decision.decision != "APPROVED" or decision.decided_by_id == row.created_by_id:
            core.fail("INDEPENDENT_LABEL_APPROVAL_REQUIRED")
        fid = row.result["finding_id"]
        if fid in findings:
            core.fail("DUPLICATE_FINDING_LABEL")
        findings.add(fid)
        labels.append({"label_id": lid, "label_digest": row.digest, **row.result,
                       "proposed_by_id": row.created_by_id, "adjudicated_by_id": decision.decided_by_id})
    labels.sort(key=lambda x: x["label_id"])
    return {"version": request.version, "examples": labels, "manifest_sha256": core.digest(labels),
            "state": "FROZEN_RESEARCH_DATASET", "subject_group_count": 1,
            "training_eligible": False, "missing_gates": ["DATA_PURPOSE_RIGHTS_REVIEW", "CROSS_CASE_SUBJECT_LEAKAGE_AUDIT", "MODEL_UPDATE_REVIEW"]}, [], request.label_ids


def lesion_track(db, case_id, request):
    if not request.same_lesion_attested:
        core.fail("SAME_LESION_REVIEW_ATTESTATION_REQUIRED")
    points = core.measurement_series(db, case_id, [o.measurement_id for o in request.observations])
    uncertainty = {o.measurement_id: o.uncertainty_ml for o in request.observations}
    for p in points:
        if p["modality"] != "IMAGE" or p["unit"].casefold() not in {"ml", "cm3", "cm^3"} or "volume" not in p["name"].casefold():
            core.fail("IMAGE_VOLUME_MEASUREMENTS_IN_ML_REQUIRED")
        if p["anatomy_system"] not in {"urinary", "renal", "kidney", "kidneys"} and "kidney" not in p["name"].casefold() and "renal" not in p["name"].casefold():
            core.fail("KIDNEY_MEASUREMENT_SCOPE_REQUIRED")
        if p["value"] < 0 or not math.isfinite(p["value"]):
            core.fail("NONNEGATIVE_FINITE_VOLUME_REQUIRED")
        p["uncertainty_ml"] = uncertainty[p["measurement_id"]]
        p["lower_ml"] = max(0, p["value"] - p["uncertainty_ml"])
        p["upper_ml"] = p["value"] + p["uncertainty_ml"]
    first, last = points[0], points[-1]
    return {"state": "LESION_CORRESPONDENCE_REVIEW_REQUIRED", "observations": points,
            "change_ml": last["value"] - first["value"],
            "change_bounds_ml": [last["lower_ml"] - first["upper_ml"], last["upper_ml"] - first["lower_ml"]],
            "percentage_change": 100 * (last["value"] / first["value"] - 1) if first["value"] > 0 else None,
            "registration": "INTER_EXAM_REGISTRATION_NOT_VALIDATED", "disease_progression_claim": False,
            "uncertainty_semantics": "Reviewer-supplied measurement bounds, not a statistical confidence interval.",
            "protocol_semantics": "Declared acquisition protocol and same-lesion correspondence require source review."}, [p["source_id"] for p in points], []


def binary_metrics(rows):
    accepted = [r for r in rows if not r["refused"]]
    observed = [r for r in accepted if r["outcome"] is not None]
    counts = {"true_positive": 0, "true_negative": 0, "false_positive": 0, "false_negative": 0}
    for r in observed:
        key = ("true_positive" if r["prediction"] else "false_negative") if r["outcome"] else ("false_positive" if r["prediction"] else "true_negative")
        counts[key] += 1
    n = len(rows)
    return {**counts, "total": n, "accepted": len(accepted), "refused": n - len(accepted),
            "adjudicated_accepted": len(observed), "pending_accepted_outcomes": len(accepted) - len(observed),
            "refusal_rate": (n - len(accepted)) / n if n else None,
            "error_rate": (counts["false_positive"] + counts["false_negative"]) / len(observed) if observed else None}


def shadow_study(db, case_id, request):
    try:
        start = date.fromisoformat(request.enrollment_start)
    except ValueError:
        core.fail("INVALID_ENROLLMENT_DATE")
    if start < date.today():
        core.fail("PROSPECTIVE_ENROLLMENT_CANNOT_START_IN_PAST")
    return {"state": "FROZEN_SHADOW_PROTOCOL", "checkpoint_sha256": request.checkpoint_sha256,
            "protocol_sha256": request.protocol_sha256, "forward_passes_executed": False,
            "clinical_workflow_influence": False, "scope": "Prospectively frozen protocol and imported local prediction receipts; no automatic clinical serving."}, [], []


def shadow_batch(db, case_id, request):
    study = core.artifact(db, case_id, request.study_id, "shadow_study")
    core.require_fresh(db, study)
    if request.checkpoint_sha256 != study.payload["checkpoint_sha256"] or request.protocol_sha256 != study.payload["protocol_sha256"]:
        core.fail("FROZEN_SHADOW_IDENTITY_MISMATCH")
    if not request.enrolled_after_freeze_attested or not request.independent_outcomes_attested:
        core.fail("SHADOW_ENROLLMENT_AND_OUTCOME_ATTESTATIONS_REQUIRED")
    if date.today() < date.fromisoformat(study.payload["enrollment_start"]):
        core.fail("SHADOW_ENROLLMENT_NOT_STARTED")
    subjects = [r.subject for r in request.rows]
    if len(subjects) != len(set(subjects)):
        core.fail("DUPLICATE_SHADOW_SUBJECT")
    existing = [r for r in core.records(db, case_id) if r.kind == "shadow_batch" and r.payload["study_id"] == study.id]
    if set(subjects) & {r["subject"] for batch in existing for r in batch.payload["rows"]}:
        core.fail("SHADOW_SUBJECT_ALREADY_RECORDED", 409)
    rows = [r.model_dump() for r in request.rows]
    groups = []
    floor = study.payload["minimum_subgroup_size"]
    for name in sorted({r["subgroup"] for r in rows}):
        subset = [r for r in rows if r["subgroup"] == name]
        groups.append({"subgroup": name, "suppressed": len(subset) < floor,
                       "metrics": binary_metrics(subset) if len(subset) >= floor else None})
    return {"state": "SHADOW_BATCH_RECORDED", "metrics": binary_metrics(rows), "subgroups": groups,
            "outcome_attestation_independently_verified": False, "forward_passes_executed": False,
            "clinical_workflow_influence": False}, request.source_ids, [study.id]


def shadow_outcomes(db, case_id, request):
    batch = core.artifact(db, case_id, request.batch_id)
    if batch.kind not in {"shadow_batch", "shadow_prediction"}:
        core.fail("SHADOW_PREDICTION_OR_BATCH_REQUIRED")
    core.require_fresh(db, batch)
    prior = {r["subject"]: r for r in (batch.result["rows"] if batch.kind == "shadow_prediction" else batch.payload["rows"])}
    subjects = [r.subject for r in request.rows]
    if len(set(subjects)) != len(subjects) or any(s not in prior or prior[s]["outcome"] is not None for s in subjects):
        core.fail("DISTINCT_PENDING_SHADOW_SUBJECTS_REQUIRED")
    return {"state": "INDEPENDENT_SHADOW_OUTCOMES_RECORDED", "outcomes_added": len(subjects),
            "predictions_changed": False, "clinical_workflow_influence": False}, request.source_ids, [batch.id]


def study_summaries(db, case_id, all_records, cache):
    studies = []
    active = []
    for r in all_records:
        decision = db.query(ResearchDecision).filter_by(artifact_id=r.id).first()
        if not core.stale_reasons(db, r, cache) and not (decision and decision.decision == "REJECTED"):
            active.append(r)
    for study in [r for r in active if r.kind == "shadow_study"]:
        batches = [r for r in active if r.kind in {"shadow_batch", "shadow_prediction"} and r.payload["study_id"] == study.id]
        updates = {row["subject"]: row["outcome"] for record in active if record.kind == "shadow_outcomes" and record.payload["batch_id"] in {b.id for b in batches} for row in record.payload["rows"]}
        observations = [{**row, "outcome": updates.get(row["subject"], row["outcome"])} for batch in batches for row in (batch.result["rows"] if batch.kind == "shadow_prediction" else batch.payload["rows"])]
        floor = study.payload["minimum_subgroup_size"]
        groups = [{"subgroup": group, "metrics": binary_metrics([r for r in observations if r["subgroup"] == group]) if sum(r["subgroup"] == group for r in observations) >= floor else None}
                  for group in sorted({r["subgroup"] for r in observations})]
        studies.append({"id": study.id, "title": study.title, "batches": len(batches), "metrics": binary_metrics(observations), "subgroups": groups})
    networks = []
    for network in [r for r in active if r.kind == "network_protocol"]:
        sites = [r for r in active if r.kind == "network_result" and r.payload["aggregate"]["network_id"] == network.id]
        counts = {key: sum(r.payload["aggregate"][key] for r in sites) for key in ["true_positive", "true_negative", "false_positive", "false_negative", "refused"]}
        n = sum(counts[k] for k in counts if k != "refused")
        networks.append({"id": network.id, "title": network.title, "sites": len(sites), "counts": counts,
                         "pooled_accuracy": (counts["true_positive"] + counts["true_negative"])/n if n else None,
                         "site_heterogeneity_evaluated": False})
    return {"shadow_studies": studies, "networks": networks}


def disagreement(db, case_id, request):
    graph = graph_for(db, case_id)
    nodes = {n["id"]: n for n in graph["nodes"]}
    if len(set(request.node_ids)) != len(request.node_ids) or any(n not in nodes for n in request.node_ids):
        core.fail("DISTINCT_CURRENT_GRAPH_NODES_REQUIRED")
    selected = [nodes[n] for n in request.node_ids]
    if any(n["kind"] not in {"measurement", "statement", "finding"} or not n.get("details", {}).get("active_evidence") for n in selected):
        core.fail("ACTIVE_EVIDENCE_NODES_REQUIRED")
    reasons = []
    for field, reason in [("examination_id", "EXAMINATION_DIFFERENCE"), ("anatomical_region", "ANATOMICAL_SCOPE_DIFFERENCE")]:
        vals = {n.get(field) or n.get("details", {}).get(field) for n in selected}
        if len(vals) > 1:
            reasons.append(reason)
    for field, reason in [("unit", "UNIT_DIFFERENCE_NO_AUTOMATIC_CONVERSION"), ("documented_date", "COLLECTION_DATE_DIFFERENCE"),
                          ("temporality", "TEMPORALITY_DIFFERENCE"), ("negation", "ASSERTION_DIFFERENCE"), ("certainty", "CERTAINTY_DIFFERENCE")]:
        vals = {str(n.get("details", {}).get(field)) for n in selected if n.get("details", {}).get(field) is not None}
        if len(vals) > 1:
            reasons.append(reason)
    ids = set(request.node_ids)
    conflicts = [c for c in graph["conflicts"] if len(ids.intersection(c["node_ids"])) >= 2]
    sources = {n.get("source_file_id") for n in selected if n.get("source_file_id")}
    if not sources:
        core.fail("SOURCE_BOUND_EVIDENCE_REQUIRED")
    return {"state": "INVESTIGATION_RECORDED", "nodes": selected, "detected_differences": reasons,
            "existing_conflicts": conflicts, "reviewer_assessment": request.assessment,
            "resolution": "INDEPENDENT_REVIEW_REQUIRED", "automatic_evidence_overwrite": False,
            "notice": "Differences can be compatible observations. No common diagnosis or independent corroboration is inferred."}, sorted(sources), []


def dynamic_twin(db, case_id, request):
    if not request.same_protocol_attested:
        core.fail("SAME_ACQUISITION_PROTOCOL_REQUIRED")
    points = core.measurement_series(db, case_id, request.measurement_ids)
    if len(points) - request.holdout_count < 4:
        core.fail("FOUR_CALIBRATION_POINTS_AND_TWO_HOLDOUT_POINTS_REQUIRED")
    if any(p["unit"].casefold() not in {"ml", "cm3", "cm^3"} or "volume" not in p["name"].casefold() or
           not any(k in p["name"].casefold() for k in ["kidney", "renal"]) or p["value"] < 0 or not math.isfinite(p["value"]) for p in points):
        core.fail("KIDNEY_VOLUME_SERIES_REQUIRED")
    train, test = points[:-request.holdout_count], points[-request.holdout_count:]
    t = np.array([p["day"] - train[0]["day"] for p in train], dtype=float)
    y = np.array([p["value"] for p in train], dtype=float)
    x0 = float(y[0])
    candidates = []
    # First-order relaxation dx/dt=k(equilibrium-x), fitted to calibration points only.
    for k in [0., .0001, .0003, .001, .003, .01, .03, .1]:
        e = np.exp(-k * t)
        basis = 1-e
        eq = float(np.dot(basis, y - x0*e) / np.dot(basis, basis)) if k else x0
        eq = max(0., min(100000., eq))
        fitted = x0*e + eq*basis
        candidates.append((float(np.mean((fitted-y)**2)), k, eq))
    _, k, eq = min(candidates)
    predictions = []
    for p in test:
        elapsed = p["day"] - train[-1]["day"]
        predicted = float(y[-1]*math.exp(-k*elapsed)+eq*(1-math.exp(-k*elapsed)))
        predictions.append({**p, "predicted_ml": predicted, "persistence_ml": float(y[-1]), "error_ml": predicted-p["value"]})
    mae = float(np.mean([abs(p["error_ml"]) for p in predictions]))
    baseline = float(np.mean([abs(p["persistence_ml"]-p["value"]) for p in predictions]))
    return {"state": "DYNAMIC_TWIN_CANDIDATE_UNVALIDATED", "method": "FIRST_ORDER_VOLUME_RELAXATION",
            "equation": "dx/dt = k * (equilibrium - x)", "parameters": {"k_per_day": k, "equilibrium_ml": eq},
            "calibration_points": train, "chronological_holdout": predictions, "holdout_mae_ml": mae,
            "persistence_mae_ml": baseline, "improves_on_persistence": mae < baseline,
            "independent_validation": False, "future_prediction_enabled": False, "clinical_deformation": False,
            "notice": "Empirical volume model only. These held-out observations share a patient with calibration; no physiology, disease mechanism or treatment response is established."}, [p["source_id"] for p in points], []


def trial_analysis(db, case_id, request):
    protocol = core.artifact(db, case_id, request.protocol_id, "trial_protocol")
    core.require_fresh(db, protocol)
    rows = [r.model_dump() for r in request.rows]
    if len({r["subject"] for r in rows}) != len(rows):
        core.fail("DUPLICATE_TRIAL_SUBJECT")
    if not request.confounders_measured_before_treatment_attested or not all(r["time_zero_aligned"] for r in rows):
        core.fail("BASELINE_CONFOUNDERS_AND_ALIGNED_TIME_ZERO_REQUIRED")
    if any(r["followup_days"] != protocol.payload["horizon_days"] for r in rows):
        core.fail("COMPLETE_FIXED_HORIZON_OUTCOMES_REQUIRED")
    floor = protocol.payload["propensity_floor"]
    if any(not floor <= r["propensity"] <= 1-floor for r in rows):
        core.fail("POSITIVITY_VIOLATION_NO_EFFECT_ESTIMATE")
    by_arm = {arm: [r for r in rows if r["treatment"] == arm] for arm in [0, 1]}
    if min(map(len, by_arm.values())) < 5:
        core.fail("FIVE_SUBJECTS_PER_ARM_REQUIRED")
    results = {}
    for arm, subset in by_arm.items():
        w = np.array([1/(r["propensity"] if arm else 1-r["propensity"]) for r in subset])
        y = np.array([r["outcome"] for r in subset])
        results[str(arm)] = {"subjects": len(subset), "weighted_risk": float(np.dot(w, y)/w.sum()),
                              "unweighted_risk": float(y.mean()), "effective_sample_size": float(w.sum()**2/np.dot(w, w)),
                              "maximum_weight": float(w.max())}
    try:  # the same rows and weights as the estimate above
        balance = covariate_balance(rows, list(protocol.payload["confounders"]))
    except BalanceInputError as exc:
        core.fail(str(exc))
    missing_evidence = ["UNMEASURED_CONFOUNDING_ASSESSMENT", "PROPENSITY_MODEL_VALIDATION", "INDEPENDENT_REVIEW"]
    if balance["state"] == "RESIDUAL_IMBALANCE":
        missing_evidence.append("ADEQUATE_COVARIATE_BALANCE")
    elif balance["state"] != "BALANCE_DEMONSTRATED_UNDER_DIAGNOSTICS":
        missing_evidence.append("COVARIATE_BALANCE_ANALYSIS")
    return {"state": "EXPLORATORY_ASSOCIATION_ONLY", "method": "NORMALIZED_INVERSE_PROPENSITY_WEIGHTING",
            "arms": results, "weighted_risk_difference": results["1"]["weighted_risk"]-results["0"]["weighted_risk"],
            "unweighted_risk_difference": results["1"]["unweighted_risk"]-results["0"]["unweighted_risk"],
            "causal_identification_established": False, "treatment_recommendation": None,
            "covariate_balance": balance, "missing_evidence": missing_evidence,
            "notice": "Supplied propensity scores and attestations are unverified. This estimator cannot establish a causal treatment effect."}, request.source_ids, [protocol.id]
