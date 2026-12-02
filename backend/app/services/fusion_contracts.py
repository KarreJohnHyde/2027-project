"""META-05 multimodal evidence contracts: deterministic alignment, separate from learned fusion.

``align`` checks typed evidence items against one question (patient, case, structure, finding, time window) and reports
what can be compared: which modalities contributed, which items were excluded and why, how many INDEPENDENT source
lineages agree or conflict, and the calibration state of every confidence. It never produces a combined probability:
confidences from different models are not averaged, multiplied or treated as independent, and two items derived from the
same source count as one lineage.

Learned fusion is a separate path. ``learned_fusion_decision`` declines unless a registered model has a matched
patient-level cohort, a defined endpoint, verified rights, patient-separated development and evaluation cohorts,
unimodal baselines it beats with an interval excluding zero, missing-modality tests, calibration and an independent
evaluation. LEARNED_FUSION_MODELS is empty: no such model exists.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

# IMAGE and SIGNAL are the coarse modalities stored on database findings (the imaging sub-modality, or which physiological
# signal, is not recorded there); the specific names are for producers that know them.
MODALITIES = frozenset({"CT", "MRI", "XRAY", "ULTRASOUND", "ENDOSCOPY", "ANGIOGRAPHY", "ECHO", "ECG", "EEG", "REPORT",
                        "LAB", "TABULAR", "LONGITUDINAL", "IMAGE", "SIGNAL"})
OUTPUT_TYPES = frozenset({"SEGMENTATION", "DETECTION", "CLASSIFICATION", "MEASUREMENT", "REPORT_STATEMENT", "LAB_VALUE",
                          "LONGITUDINAL_OBSERVATION", "EVALUATED_PREDICTION"})
ASSERTIONS = frozenset({"PRESENT", "ABSENT", "UNCERTAIN"})
LATERALITIES = frozenset({"LEFT", "RIGHT", "BILATERAL", "MIDLINE", "NOT_APPLICABLE", "UNKNOWN"})
CONFIDENCE_SEMANTICS = frozenset({"CALIBRATED_PROBABILITY", "RAW_SCORE", "NONE"})
ELIGIBILITY = frozenset({"ELIGIBLE", "OUT_OF_DISTRIBUTION", "REFUSED", "NOT_APPLICABLE"})
EVALUATION = frozenset({"RESEARCH_EVALUATED", "UNVALIDATED", "FAILED_EVALUATION", "NOT_A_MODEL"})
FUSION_ARCHITECTURES = frozenset({"late", "early", "intermediate", "stacking", "cross_attention", "transformer",
                                  "calibrated_ensemble"})


@dataclass(frozen=True)
class EvidenceItem:
    patient_ref: str
    case_id: int
    examination_id: Optional[int]
    source_id: str
    modality: str
    output_type: str
    structure: Optional[str]
    laterality: str
    finding: str
    assertion: str
    observed_at: Optional[datetime]
    value: Optional[float] = None
    unit: Optional[str] = None
    model_id: Optional[str] = None
    checkpoint: Optional[str] = None
    calibration_version: Optional[str] = None
    confidence: Optional[float] = None
    confidence_semantics: str = "NONE"
    uncertainty: Optional[dict] = None
    input_eligibility: str = "ELIGIBLE"
    evaluation_status: str = "NOT_A_MODEL"
    derived_from: tuple[str, ...] = ()  # upstream source ids: a report read from the same scan is not independent


@dataclass(frozen=True)
class FusionQuery:
    patient_ref: str
    case_id: int
    finding: str
    structure: Optional[str] = None   # None: any structure (only safe for whole-body findings)
    laterality: Optional[str] = None  # None: not side-specific
    index_date: Optional[datetime] = None
    window_days: Optional[float] = None


def _k(text: Optional[str]) -> str:
    return "" if text is None else str(text).strip().casefold()


def _aware(value) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def item_exclusions(query: FusionQuery, item: EvidenceItem) -> list[str]:
    """Reasons this item cannot be used for this question (empty = usable). Different patient is reported separately by
    ``align`` because it refuses the whole request."""
    reasons = []
    if item.modality not in MODALITIES:
        reasons.append("UNSUPPORTED_MODALITY")
    if item.output_type not in OUTPUT_TYPES:
        reasons.append("UNSUPPORTED_OUTPUT_TYPE")
    if item.assertion not in ASSERTIONS or item.laterality not in LATERALITIES:
        reasons.append("INVALID_CONTRACT_VALUE")
    if item.case_id != query.case_id:
        reasons.append("DIFFERENT_CASE")
    if _k(item.finding) != _k(query.finding):
        reasons.append("DIFFERENT_FINDING")
    if query.structure is not None and _k(item.structure) != _k(query.structure):
        reasons.append("INCOMPATIBLE_ANATOMICAL_STRUCTURE" if item.structure else "STRUCTURE_NOT_ESTABLISHED")
    if query.laterality is not None and item.laterality not in ("BILATERAL",) and item.laterality != query.laterality:
        reasons.append("LATERALITY_UNKNOWN" if item.laterality == "UNKNOWN" else "INCORRECT_LATERALITY")
    if item.observed_at is not None and not _aware(item.observed_at):
        reasons.append("TIMESTAMP_WITHOUT_TIMEZONE")
    if query.index_date is not None and query.window_days is not None:
        if item.observed_at is None or not _aware(item.observed_at):
            reasons.append("TIMESTAMP_REQUIRED_FOR_TIME_WINDOW")
        elif abs((item.observed_at - query.index_date).total_seconds()) / 86400 > query.window_days:
            reasons.append("OUTSIDE_TIME_WINDOW")
    if item.input_eligibility != "ELIGIBLE":
        reasons.append("INPUT_" + item.input_eligibility if item.input_eligibility in ELIGIBILITY else "INPUT_ELIGIBILITY_INVALID")
    if item.evaluation_status == "FAILED_EVALUATION":
        reasons.append("MODEL_FAILED_EVALUATION")
    elif item.evaluation_status not in EVALUATION:
        reasons.append("EVALUATION_STATUS_INVALID")
    if item.confidence is not None:
        if isinstance(item.confidence, bool) or not isinstance(item.confidence, (int, float)) or \
                not math.isfinite(item.confidence) or not 0 <= item.confidence <= 1:
            reasons.append("INVALID_CONFIDENCE")
        elif item.confidence_semantics not in ("CALIBRATED_PROBABILITY", "RAW_SCORE"):
            reasons.append("CONFIDENCE_WITHOUT_SEMANTICS")
    if item.confidence_semantics == "CALIBRATED_PROBABILITY" and not item.calibration_version:
        reasons.append("CALIBRATED_CLAIM_WITHOUT_CALIBRATION_VERSION")
    if item.value is not None and not item.unit:
        reasons.append("VALUE_WITHOUT_UNIT")
    return reasons


def _lineage_roots(items: list[EvidenceItem]) -> dict[str, str]:
    """Map each source id to the root of its lineage (union-find over source_id and derived_from)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for item in items:
        find(item.source_id)
        for upstream in item.derived_from:  # the upstream source becomes the lineage's root
            root_item, root_upstream = find(item.source_id), find(upstream)
            if root_item != root_upstream:
                parent[root_item] = root_upstream
    return {item.source_id: find(item.source_id) for item in items}


def align(query: FusionQuery, items: Iterable[EvidenceItem]) -> dict:
    items = list(items)
    if any(item.patient_ref != query.patient_ref for item in items):
        return {"status": "REFUSED", "reasons": ["DIFFERENT_PATIENT_EVIDENCE"], "combined_probability": None,
                "learned_fusion": learned_fusion_decision({i.modality for i in items})}
    excluded: list[dict] = []
    usable: list[EvidenceItem] = []
    seen: dict[str, EvidenceItem] = {}
    for item in items:
        if item.source_id in seen:
            if seen[item.source_id] == item:
                excluded.append({"source_id": item.source_id, "reasons": ["DUPLICATE_EVIDENCE"]})
            else:
                excluded.append({"source_id": item.source_id, "reasons": ["CONFLICTING_DUPLICATE_SOURCE_ID"]})
            continue
        seen[item.source_id] = item
        reasons = item_exclusions(query, item)
        (excluded.append({"source_id": item.source_id, "reasons": reasons}) if reasons else usable.append(item))
    # Units: values for the same finding must share a unit; no silent conversion.
    units = {_k(i.unit) for i in usable if i.value is not None}
    if len(units) > 1:
        excluded.extend({"source_id": i.source_id, "reasons": ["INCOMPATIBLE_UNITS"]} for i in usable if i.value is not None)
        usable = [i for i in usable if i.value is None]
    roots = _lineage_roots(usable)
    lineages: dict[str, list[EvidenceItem]] = {}
    for item in usable:
        lineages.setdefault(roots[item.source_id], []).append(item)
    lineage_assertions = {}
    for root, members in lineages.items():
        stated = {m.assertion for m in members}
        lineage_assertions[root] = stated.pop() if len(stated) == 1 else "INTERNALLY_CONFLICTING"
    present = sorted(r for r, a in lineage_assertions.items() if a == "PRESENT")
    absent = sorted(r for r, a in lineage_assertions.items() if a == "ABSENT")
    if not usable:
        status = "NO_ELIGIBLE_EVIDENCE"
    elif "INTERNALLY_CONFLICTING" in lineage_assertions.values() or (present and absent):
        status = "CONFLICTING"
    elif len(lineages) == 1:
        status = "SINGLE_LINEAGE"
    elif present and not absent and len(present) == len(lineages):
        status = "CONCORDANT_PRESENT"
    elif absent and not present and len(absent) == len(lineages):
        status = "CONCORDANT_ABSENT"
    else:
        status = "INCONCLUSIVE"
    return {
        "status": status, "reasons": [],
        "query": {"case_id": query.case_id, "finding": query.finding, "structure": query.structure,
                  "laterality": query.laterality},
        "modalities_present": sorted({i.modality for i in usable}),
        "independent_lineages": len(lineages),
        "lineages": [{"root_source_id": root, "assertion": lineage_assertions[root],
                      "items": [{"source_id": m.source_id, "modality": m.modality, "output_type": m.output_type,
                                 "model_id": m.model_id, "checkpoint": m.checkpoint,
                                 "confidence": m.confidence, "confidence_semantics": m.confidence_semantics,
                                 "calibration_version": m.calibration_version, "evaluation_status": m.evaluation_status,
                                 "uncertainty": m.uncertainty} for m in members]}
                     for root, members in sorted(lineages.items())],
        "conflicts": {"present_lineages": present, "absent_lineages": absent} if status == "CONFLICTING" else None,
        "excluded": excluded,
        "uncalibrated_confidences": sum(1 for i in usable if i.confidence_semantics == "RAW_SCORE"),
        "combined_probability": None,
        "method": "DETERMINISTIC_ALIGNMENT_NOT_LEARNED_FUSION",
        "notice": "Agreement between sources is not a validated fused prediction; derived items count once.",
        "learned_fusion": learned_fusion_decision({i.modality for i in usable}),
    }


@dataclass(frozen=True)
class LearnedFusionModel:
    """What a learned fusion model must declare before it may run. All fields are evidence pointers or measured values."""
    model_id: str
    version: str
    architecture: str
    endpoint: str
    modalities: frozenset
    matched_patients_development: int
    matched_patients_evaluation: int
    patient_separated: bool
    dataset_rights_verified: bool
    best_unimodal_metric: float
    fused_metric: float
    fused_minus_unimodal_ci95: tuple[float, float]
    missing_modality_tested: bool
    calibration_artifact: Optional[str]
    independent_evaluation: Optional[str]
    selection_rule_registered: bool = True
    notes: tuple[str, ...] = field(default_factory=tuple)


LEARNED_FUSION_MODELS: dict[str, LearnedFusionModel] = {}


def learned_fusion_refusals(model: LearnedFusionModel) -> list[str]:
    reasons = []
    if model.architecture not in FUSION_ARCHITECTURES:
        reasons.append("UNKNOWN_FUSION_ARCHITECTURE")
    if len(model.modalities) < 2:
        reasons.append("FUSION_NEEDS_TWO_OR_MORE_MODALITIES")
    if model.matched_patients_development < 1 or model.matched_patients_evaluation < 1:
        reasons.append("NO_MATCHED_PATIENT_COHORT")
    if not model.patient_separated:
        reasons.append("COHORTS_NOT_PATIENT_SEPARATED")
    if not model.dataset_rights_verified:
        reasons.append("DATASET_RIGHTS_NOT_VERIFIED")
    if not model.selection_rule_registered:
        reasons.append("SELECTION_RULE_NOT_REGISTERED")
    low, high = model.fused_minus_unimodal_ci95
    if not low > 0:
        reasons.append("NO_DEMONSTRATED_GAIN_OVER_BEST_UNIMODAL_BASELINE")
    if not model.missing_modality_tested:
        reasons.append("MISSING_MODALITY_BEHAVIOUR_UNTESTED")
    if not model.calibration_artifact:
        reasons.append("NOT_CALIBRATED")
    if not model.independent_evaluation:
        reasons.append("NO_INDEPENDENT_EVALUATION")
    return reasons


def learned_fusion_decision(modalities: set, *, registry: Optional[dict] = None) -> dict:
    registry = LEARNED_FUSION_MODELS if registry is None else registry
    candidates = [m for m in registry.values() if set(m.modalities) <= set(modalities)]
    if not candidates:
        return {"status": "DECLINED", "reasons": ["NO_VALIDATED_FUSION_MODEL_FOR_THESE_MODALITIES"], "model": None}
    for model in candidates:
        if not learned_fusion_refusals(model):
            return {"status": "AVAILABLE", "reasons": [], "model": {"model_id": model.model_id, "version": model.version}}
    return {"status": "DECLINED", "reasons": sorted({r for m in candidates for r in learned_fusion_refusals(m)}),
            "model": None}
