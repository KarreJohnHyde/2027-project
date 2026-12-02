"""
Masked Gated Multimodal Fusion Module for MedTwin.
Implements Section VI-C (Equations 8-10) and Algorithm 1 (Lines 13-16) of the IEEE manuscript.

STRICT MEDICAL EVIDENCE AND PROTOCOL SAFEGUARDS:
1. If sum(m_k) == 0:
   Abstains immediately before Eq. (9) is evaluated. Returns ABSTAIN(missing input).
2. If sum(m_k) == 1:
   Fusion is NOT RUN. Presents individual modality finding directly without artificial fusion.
3. If sum(m_k) >= 2:
   Fusion is NOT RUN either: no validated paired fusion model or compatible encoders exist in this deployment, so the
   service records NOT_RUN and never produces a fused prediction. Equations 8-10 are implemented and unit-tested on
   synthetic tensors in fusion_layer.py; paired same-patient evaluation lives in paired_evaluation.py. A case-level
   fused prediction requires a validated paired cohort first.
   Artificial pairing of unrelated public datasets is explicitly prohibited.
"""

from typing import Dict, Any
from sqlalchemy.orm import Session

from app.models.entities import Finding, MultimodalFusionRecord, EvidenceStatus
from app.services.evidence_synthesis import eligible_upload, synthesize


def _assertion(finding: Finding) -> str:
    statements = list(finding.report_statements or [])
    if not statements:
        return "PRESENT"
    negated = {s.negation == "NEGATED" for s in statements}
    return "ABSENT" if negated == {True} else "UNCERTAIN" if len(negated) > 1 else "PRESENT"


def evidence_items_from_findings(case_id: int, findings) -> list:
    """Map stored findings to META-05 evidence items, conservatively.

    - Identity is case-scoped (``case:<id>``).
    - Findings from the same upload share a lineage, so they never corroborate each other.
    - Confidence is the RAW score: no approved calibration artifact exists, and a stored calibrated value is kept only
      as context.
    - Structure is only what passed the L2 gate (normally none), and laterality is UNKNOWN.
    """
    from datetime import timezone
    from app.services.fusion_contracts import EvidenceItem

    items = []
    for f in findings:
        run = f.inference_run
        upload = run.file if run is not None else None
        exam = upload.examination if upload is not None and hasattr(upload, "examination") else None
        observed = exam.exam_date.replace(tzinfo=timezone.utc) if exam is not None and exam.exam_date else None
        modality = f.modality.value
        items.append(EvidenceItem(
            patient_ref=f"case:{case_id}", case_id=f.case_id, examination_id=upload.examination_id if upload else None,
            source_id=f"finding:{f.id}", modality=modality,
            output_type="REPORT_STATEMENT" if modality == "REPORT" else "CLASSIFICATION",
            structure=f.anatomical_region, laterality="UNKNOWN", finding=f.label, assertion=_assertion(f),
            observed_at=observed, model_id=run.model_name if run else None, checkpoint=run.model_version if run else None,
            confidence=f.raw_confidence, confidence_semantics="RAW_SCORE" if f.raw_confidence is not None else "NONE",
            uncertainty={"stored_calibration_status": f.calibration_status},
            evaluation_status="UNVALIDATED" if run else "NOT_A_MODEL",
            derived_from=(f"upload:{upload.id}",) if upload is not None else ()))
    return items


def case_evidence_alignment(case_id: int, db: Session) -> Dict[str, Any]:
    """META-05 deterministic alignment for every finding label in the case (per label, any structure, side unknown).
    Read-only: nothing is stored and no fused prediction is produced."""
    from app.services.fusion_contracts import FusionQuery, align

    findings = db.query(Finding).filter(Finding.case_id == case_id, Finding.failure_reason.is_(None)).all()
    findings = [f for f in findings if f.inference_run is None or
                (f.inference_run.case_id == case_id and eligible_upload(f.inference_run.file, case_id))]
    items = evidence_items_from_findings(case_id, findings)
    labels = sorted({i.finding for i in items})
    return {"case_id": case_id, "method": "DETERMINISTIC_ALIGNMENT_NOT_LEARNED_FUSION",
            "alignments": {label: align(FusionQuery(patient_ref=f"case:{case_id}", case_id=case_id, finding=label), items)
                           for label in labels},
            "stored": False}


def evaluate_multimodal_fusion(
    case_id: int,
    db: Session,
) -> Dict[str, Any]:
    """
    Evaluates multimodal evidence for a case according to Algorithm 1.
    """
    # 1. Fetch valid, associated findings for this case
    findings = db.query(Finding).filter(
        Finding.case_id == case_id,
        Finding.failure_reason.is_(None),
        Finding.review_status.in_([
            EvidenceStatus.PENDING_HUMAN_REVIEW,
            EvidenceStatus.COMPLETED,
        ]),
    ).all()

    synthesis = synthesize(case_id, db)
    # Linked findings inherit their upload's association/withdrawal boundaries.
    findings = [f for f in findings if f.inference_run is None or
                (f.inference_run.case_id == case_id and eligible_upload(f.inference_run.file, case_id))]
    # The legacy predictive gate is separate from the complete evidence inventory.
    modality_findings = {}
    for f in findings:
        modality_findings[f.modality.value] = f

    # 2. Build modality availability mask m_k in {0, 1}
    mask = {
        "IMAGE": 1 if "IMAGE" in modality_findings else 0,
        "ECG": 1 if "ECG" in modality_findings else 0,
        "REPORT": 1 if "REPORT" in modality_findings else 0
    }
    active_count = sum(mask.values())

    # 3. Condition A: All modalities missing (sum(m_k) == 0)
    # Line 14 of Algorithm 1: return ABSTAIN(missing input), Eq. 9 is NOT evaluated
    if active_count == 0:
        record = MultimodalFusionRecord(
            case_id=case_id,
            modality_mask=mask,
            active_modalities_count=0,
            gated_weights=None,
            fused_status=EvidenceStatus.ABSTAIN,
            fused_prediction=None,
            evidence_synthesis=synthesis,
            paired_data_validated=False,
            abstention_reason="ABSTAIN: No valid, associated modalities available for case."
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return {
            "id": record.id,
            "evidence_synthesis": synthesis,
            "case_id": case_id,
            "modality_mask": mask,
            "active_modalities_count": 0,
            "gated_weights": None,
            "fused_status": EvidenceStatus.ABSTAIN.value,
            "fused_prediction": None,
            "paired_data_validated": False,
            "abstention_reason": "ABSTAIN: No valid, associated modalities available for case."
        }

    # 4. Condition B: Single modality available (sum(m_k) == 1)
    # Line 16 of Algorithm 1: fusion is NOT RUN
    if active_count == 1:
        present_mod = [k for k, v in mask.items() if v == 1][0]
        finding = modality_findings[present_mod]
        record = MultimodalFusionRecord(
            case_id=case_id,
            modality_mask=mask,
            active_modalities_count=1,
            gated_weights=None,
            fused_status=EvidenceStatus.NOT_RUN,
            fused_prediction={
                "dominant_modality": present_mod,
                "finding_label": finding.label,
                "confidence": None
            },
            evidence_synthesis=synthesis,
            paired_data_validated=False,
            abstention_reason=f"NOT RUN: Single modality ({present_mod}) present. Multi-modality fusion unnecessary."
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return {
            "id": record.id,
            "evidence_synthesis": synthesis,
            "case_id": case_id,
            "modality_mask": mask,
            "active_modalities_count": 1,
            "gated_weights": record.gated_weights,
            "fused_status": EvidenceStatus.NOT_RUN.value,
            "fused_prediction": record.fused_prediction,
            "paired_data_validated": False,
            "abstention_reason": record.abstention_reason
        }

    # 5. Condition C: At least two modalities present (sum(m_k) >= 2).
    # Findings in one case are not, by themselves, proof that a validated paired
    # fusion cohort and compatible feature encoders exist. The mathematical layer
    # above is unit-testable with explicit synthetic tensors, but the case-level
    # service must not fabricate embeddings or a composite prediction.
    record = MultimodalFusionRecord(
        case_id=case_id,
        modality_mask=mask,
        active_modalities_count=active_count,
        gated_weights=None,
        fused_status=EvidenceStatus.NOT_RUN,
        fused_prediction=None,
        evidence_synthesis=synthesis,
        paired_data_validated=False,
        abstention_reason="NOT RUN: Fusion requires genuinely paired same-patient data, compatible validated encoders, and a validated fusion model."
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return {
        "id": record.id,
        "evidence_synthesis": synthesis,
        "case_id": case_id,
        "modality_mask": mask,
        "active_modalities_count": active_count,
        "gated_weights": None,
        "fused_status": EvidenceStatus.NOT_RUN.value,
        "fused_prediction": None,
        "paired_data_validated": False,
        "abstention_reason": record.abstention_reason
    }
