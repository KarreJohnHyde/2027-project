"""Read-only scientific target assessment for frozen, registry-pinned research evaluations."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
import operator
from pathlib import Path
import re
import tempfile
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.services import model_registry, resource_rights
from app.services.terminology import ANALYTES_BY_NAME, normalise_unit

Text = Annotated[str, Field(min_length=1, max_length=500)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Number = Annotated[Decimal, Field(max_digits=80, decimal_places=65, allow_inf_nan=False)]
Count = Annotated[int, Field(ge=0, strict=True)]
Positive = Annotated[int, Field(gt=0, strict=True)]
TARGET = Decimal("0.98")
COMPARE = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}
PASS = {"TARGET_MET_WITH_CI_SUPPORT", "TARGET_MET_POINT_ESTIMATE"}
REFUSAL_BOUND = Decimal("0.02")
# Every lower-is-better metric needs a registered unit family (R3); an unregistered one is a configuration failure.
ERROR_UNITS = {"brier": "squared_probability", "ece": "fraction", "incorrect_refusal_rate": "fraction",
               "unsupported_input_acceptance": "fraction", "fpr": "fraction", "fnr": "fraction",
               "mae": "native_endpoint_unit", "rmse": "native_endpoint_unit", "volume_error": "native_volume_unit",
               "false_alarms_per_hour": "events_per_hour", "hd95": "native_distance_unit",
               "assd": "native_distance_unit", "tre": "millimetres", "cer": "error_ratio", "wer": "error_ratio"}
# Owner decision (R2, R5): input eligibility comes from independent, predeclared benchmark annotations. Coverage and
# incorrect refusal are measured over eligible inputs only, so safely refusing an unsupported input never lowers coverage;
# unsupported inputs that receive a prediction are measured separately. The bounds are fixed for every protocol.
CONTROL_DENOMINATORS = {"coverage": "eligible_inputs", "incorrect_refusal_rate": "eligible_inputs",
                        "unsupported_input_acceptance": "unsupported_inputs", "unsupported_input_rejection": "unsupported_inputs"}
CONTROL_BOUNDS = {"coverage": (">", TARGET), "incorrect_refusal_rate": ("<", REFUSAL_BOUND),
                  "unsupported_input_acceptance": ("<", REFUSAL_BOUND), "unsupported_input_rejection": (">", TARGET)}
DISTANCE_UNITS = {"m", "cm", "mm", "µm", "μm", "um", "nm", "px", "pixel", "pixels", "voxel", "voxels",
                  "metre", "meter", "centimetre", "centimeter", "millimetre", "millimeter",
                  "metres", "meters", "centimetres", "centimeters", "millimetres", "millimeters"}
UNIT_FAMILIES = {
    "millimetres": {"mm", "millimeter", "millimetre", "millimeters", "millimetres"},
    "native_distance_unit": DISTANCE_UNITS,
    "native_volume_unit": {"L", "l", "mL", "ml", "µL", "μL", "uL", "mm³", "mm^3", "mm3",
                           "cm³", "cm^3", "cm3", "m³", "m^3", "m3", "voxel", "voxels"},
    "events_per_hour": {"events_per_hour", "false_alarms_per_hour", "events/hour", "events/h", "alarms/hour",
                        "alarms/h", "false alarms per hour", "1/hour", "1/h", "h^-1", "h⁻¹"},
}
# General endpoint errors may also use the canonical units of a registered laboratory analyte.
ENDPOINT_UNITS = {"percentage points", "%", "fraction", "mmHg", "s", "ms", "min", "h", "days",
                  "kg", "g", "bpm", "mm", "cm", "m", "mL", "L", "degrees", "°C", "°F"}
UNRESOLVED_UNITS = {"na", "none", "tbd", "unknown", "unspecified", "undefined", "pending", "unit", "units",
                    "native", "nativeunit", "nativeunits", "endpointunit", "endpointunits", "nativedistanceunit",
                    "nativeendpointunit", "nativeendpointunits", "arbitraryunits", "asreported", "notapplicable"}
CLASSIFICATION_TASKS = {"classification", "multiclass", "image_classification", "multilabel_ecg_classification",
                        "multilabel_image_classification", "tabular_classification", "ecg_beat_classification"}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Artifact(Contract):
    path: Text
    sha256: Digest


class Binding(Contract):
    protocol: Artifact
    evaluation: Artifact | None = None


class FreezeReceipt(Contract):
    schema_version: Literal["medtwin.strict-target-freeze.v1"]
    protocol_sha256: Digest
    registered_at: AwareDatetime


class Scope(Contract):
    model_id: Text
    task: Text
    checkpoint_sha256: Digest
    dataset_id: Text
    dataset_version: Text
    split_sha256: Digest
    population: Text


class RowKey(Contract):
    metric: Text
    class_label: Text
    subgroup: Text

    def key(self):
        return self.metric, self.class_label, self.subgroup


class Requirement(RowKey):
    direction: Literal["higher", "lower"]
    comparison: Literal[">", ">=", "<", "<="]
    unit: Text
    target: Number
    required: bool = Field(strict=True)
    applicable: bool = Field(strict=True)
    applicability_rationale: Text
    denominator_type: Text
    minimum_n: Positive
    minimum_patients: Positive

    @model_validator(mode="after")
    def check_direction(self):
        if (self.direction == "higher") != self.comparison.startswith(">"):
            raise ValueError("Invalid bound for direction")
        if self.unit == "fraction" and not 0 <= self.target <= 1:
            raise ValueError("Fraction out of range")
        unit_key = re.sub(r"[\W_]+", "", self.unit.casefold())
        if (not unit_key and self.unit != "%") or unit_key in UNRESOLVED_UNITS:
            raise ValueError("Declare a resolved unit before protocol freeze")
        if self.direction == "lower" and self.metric not in ERROR_UNITS:
            raise ValueError("A lower-is-better metric needs a registered unit family")
        if self.metric in CONTROL_BOUNDS and (self.comparison, self.target) != CONTROL_BOUNDS[self.metric]:
            raise ValueError(f"{self.metric} has the fixed bound {CONTROL_BOUNDS[self.metric][0]} {CONTROL_BOUNDS[self.metric][1]}")
        if self.direction == "higher" and self.metric != "coverage":
            if (self.unit, self.comparison, self.target) != ("fraction", ">", TARGET):
                raise ValueError("Bounded research target must be strictly greater than 0.98")
        if self.metric in ERROR_UNITS:
            if self.direction != "lower" or self.target < 0:
                raise ValueError("Error metric requires a nonnegative upper bound")
            expected = ERROR_UNITS[self.metric]
            # MAE and RMSE use the prespecified outcome's own resolved unit, e.g. mg/dL.
            if expected == "native_endpoint_unit" and self.unit not in ENDPOINT_UNITS:
                if normalise_unit(self.unit) != self.unit or not any(
                    analyte.units and re.fullmatch(analyte.units, self.unit, re.IGNORECASE)
                    for analyte in ANALYTES_BY_NAME.values()
                ):
                    raise ValueError("Unregistered endpoint unit")
            if expected != "native_endpoint_unit" and self.unit not in UNIT_FAMILIES.get(expected, {expected}):
                raise ValueError(f"{self.metric} requires the unit {expected}")
        if self.metric == "coverage" and self.unit != "fraction":
            raise ValueError("Coverage requires a fraction")
        if self.metric == "coverage" and self.direction != "higher":
            raise ValueError("Coverage needs a floor")
        return self


class Protocol(Contract):
    schema_version: Literal["medtwin.strict-target-protocol.v3"]
    protocol_id: Text
    scope: Scope
    frozen_at: AwareDatetime
    # Independent, predeclared benchmark annotations that mark each input eligible or unsupported (R5).
    eligibility_annotations_sha256: Digest
    eligibility_annotations_path: Text
    owner: Text
    operating_point: Text
    aggregation: Text
    ci_method: Text
    confidence_level: Decimal = Field(gt=0, lt=1)
    ci_scope: Literal["per_metric", "simultaneous_required_metrics"]
    subgroups: list[Text] = Field(min_length=1)
    metrics: list[Requirement] = Field(min_length=1, max_length=20000)


class Measurement(RowKey):
    raw_value: Number | None
    ci_low: Number | None = None
    ci_high: Number | None = None
    support_n: Count
    support_patients: Count
    numerator: Count | None = None

    @model_validator(mode="after")
    def check_interval(self):
        if (self.ci_low is None) != (self.ci_high is None):
            raise ValueError("Incomplete interval")
        if self.ci_low is not None and (self.raw_value is None or self.ci_low > self.ci_high):
            raise ValueError("Invalid interval")
        if self.support_patients > self.support_n:
            raise ValueError("Patient count exceeds observations")
        if self.numerator is not None and self.numerator > self.support_n:
            raise ValueError("Numerator exceeds denominator")
        return self


class Evaluation(Contract):
    schema_version: Literal["medtwin.strict-target-evidence.v3"]
    scope: Scope
    protocol_sha256: Digest
    evaluated_at: AwareDatetime
    first_outcome_access_at: AwareDatetime
    independent_reviewer: Text
    cohort_kind: Literal["INDEPENDENT_RESEARCH_COHORT", "DEVELOPMENT", "SYNTHETIC"]
    split_manifest: Artifact
    split: Literal["development", "validation", "test", "external_test"]
    test_exposed: bool = Field(strict=True)
    patient_disjoint: bool = Field(strict=True)
    independent_reference: bool = Field(strict=True)
    dataset_sha256: Digest
    annotations_sha256: Digest
    eligibility_annotations_sha256: Digest
    inputs_with_unknown_eligibility: Count
    input_dispositions: dict[Digest, Literal["PREDICTION", "REFUSAL", "FAILURE"]]
    measurements: list[Measurement] = Field(max_length=20000)


class BenchmarkInput(Contract):
    patient_key: Digest
    eligibility: Literal["ELIGIBLE", "WRONG_ORGAN", "UNSUPPORTED_MODALITY", "CORRUPT",
                         "OUT_OF_DISTRIBUTION", "OTHER_UNSUPPORTED", "UNKNOWN"]
    class_labels: list[Text]
    subgroups: list[Text]


class EligibilityBenchmark(Contract):
    schema_version: Literal["medtwin.input-eligibility.v1"]
    source: Literal["INDEPENDENT_BENCHMARK_ANNOTATIONS"]
    annotator: Text
    annotated_at: AwareDatetime
    split_sha256: Digest
    inputs: dict[Digest, BenchmarkInput] = Field(min_length=1)


class GateError(ValueError):
    pass


def _path(root: Path, value: str):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise GateError("ARTIFACT_OUTSIDE_WORKSPACE")
    return path


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise GateError("DUPLICATE_JSON_FIELD")
        result[key] = value
    return result


def _read(root, reference, schema):
    path = _path(root, reference.path)
    with path.open("rb") as handle:
        content = handle.read(8 * 1024**2 + 1)
    if len(content) > 8 * 1024**2:
        raise GateError("ARTIFACT_TOO_LARGE")
    if hashlib.sha256(content).hexdigest() != reference.sha256:
        raise GateError("ARTIFACT_DIGEST_MISMATCH")
    return schema.model_validate(json.loads(content, parse_float=Decimal, object_pairs_hook=_unique_fields))


def _core_metrics(task: str):
    if task in CLASSIFICATION_TASKS:
        return ("precision", "recall", "sensitivity", "specificity", "f1", "auroc", "auprc")
    if task in {"segmentation", "semantic_segmentation", "volumetric_semantic_segmentation"}:
        return ("dice", "iou", "lesion_sensitivity", "surface_dice", "hd95")
    if task == "object_detection":
        return ("ap50", "map", "precision", "recall", "f1")
    if task in {"video_regression", "regression", "forecast"}:
        return ("mae", "rmse")
    if task == "survival_prediction":
        return ("c_index", "brier")
    return {
        "entity_assertion_temporality_extraction": ("entity_precision", "entity_recall", "entity_f1", "assertion_correctness", "temporality_correctness"),
        "concept_annotation": ("entity_precision", "entity_recall", "entity_f1", "concept_link_correctness"),
        "biomedical_entity_recognition": ("entity_precision", "entity_recall", "entity_f1"),
        "context_assertion_comparison": ("assertion_precision", "assertion_recall", "assertion_f1"),
        "entity_relation_extraction": ("relation_precision", "relation_recall", "relation_f1"),
        "ocr": ("cer", "wer", "value_correctness"),
    }.get(task, ())


def prospective_requirements(model, subgroups):
    """Minimum candidate denominator, inferred from the task declaration before any outcome is inspected."""
    task = model["task"]
    core = _core_metrics(task)
    if not core:
        return []
    classes = model.get("supported_classes") or ["all"]
    overall = list(CONTROL_BOUNDS)
    if task in CLASSIFICATION_TASKS:
        overall.extend(("accuracy", "balanced_accuracy", "ece", "brier"))
    keys = dict.fromkeys((metric, label, group) for group in subgroups for label in classes for metric in core)
    if task in CLASSIFICATION_TASKS:
        keys.update(dict.fromkeys((metric, label, group) for group in subgroups for label in classes
                                  for metric in ("coverage", "incorrect_refusal_rate")))
    keys.update(dict.fromkeys((metric, "all", group) for group in subgroups for metric in overall))
    rows = []
    for metric, label, group in keys:
        lower = metric in ERROR_UNITS
        strict = not lower and metric != "coverage"
        comparison, target = CONTROL_BOUNDS.get(metric, (">" if strict else None, TARGET if strict else None))
        unit = ERROR_UNITS.get(metric, "fraction")
        if metric in {"mae", "rmse"} and label == "ejection_fraction_percent":
            unit = "percentage points"
        rows.append({"metric": metric, "class_label": label, "subgroup": group,
                     "direction": "lower" if lower else "higher", "unit": unit,
                     "comparison": comparison, "target": float(target) if target is not None else None,
                     "denominator_type": CONTROL_DENOMINATORS.get(metric),
                     "status": "PROSPECTIVE_SCOPE_REVIEW_REQUIRED"})
    return rows


def _now():
    return datetime.now(timezone.utc)


def _receipt_path(root, scope):
    identity = json.dumps([scope.model_id, scope.task, scope.checkpoint_sha256, scope.split_sha256], separators=(",", ":"))
    name = hashlib.sha256(identity.encode()).hexdigest()
    return _path(root, f"docs/validation/protocols/evidence/strict-targets/{name}.json")


def _receipt(root, protocol, binding):
    path = _receipt_path(root, protocol.scope)
    if not path.is_file():
        raise GateError("PROSPECTIVE_FREEZE_RECEIPT_MISSING")
    receipt = FreezeReceipt.model_validate_json(path.read_bytes())
    if receipt.protocol_sha256 != binding.protocol.sha256:
        raise GateError("FROZEN_PROTOCOL_CANNOT_BE_REPLACED")
    if not protocol.frozen_at <= receipt.registered_at <= _now():
        raise GateError("FREEZE_RECEIPT_TIME_INVALID")
    return receipt


def _benchmark(root, model, protocol):
    reference = Artifact(path=protocol.eligibility_annotations_path, sha256=protocol.eligibility_annotations_sha256)
    benchmark = _read(root, reference, EligibilityBenchmark)
    if (benchmark.split_sha256 != protocol.scope.split_sha256 or benchmark.annotated_at > protocol.frozen_at
            or benchmark.annotator.casefold() == protocol.owner.casefold()):
        raise GateError("INDEPENDENT_ELIGIBILITY_REFERENCE_REQUIRED")
    groups = set(protocol.subgroups)
    classes = set(model.get("supported_classes") or [])
    for item in benchmark.inputs.values():
        if (set(item.subgroups) - groups or set(item.class_labels) - classes
                or len(set(item.subgroups)) != len(item.subgroups) or len(set(item.class_labels)) != len(item.class_labels)):
            raise GateError("BENCHMARK_STRATUM_UNDECLARED")
        if item.eligibility == "UNKNOWN":
            raise GateError("INPUT_ELIGIBILITY_UNKNOWN")
    return benchmark


def _benchmark_counts(benchmark, evaluation):
    if benchmark.inputs.keys() != evaluation.input_dispositions.keys():
        raise GateError("BENCHMARK_INPUT_SET_MISMATCH")
    totals = defaultdict(int)
    numerators = defaultdict(int)
    patients = defaultdict(set)
    for key, item in benchmark.inputs.items():
        disposition = evaluation.input_dispositions[key]
        if item.eligibility == "ELIGIBLE":
            labels = {"all", *item.class_labels}
            measures = {"coverage": disposition == "PREDICTION", "incorrect_refusal_rate": disposition != "PREDICTION"}
        else:
            labels = {"all"}
            # A failed job produced neither a prediction nor an explicit safe refusal.
            measures = {"unsupported_input_acceptance": disposition == "PREDICTION",
                        "unsupported_input_rejection": disposition == "REFUSAL"}
        for label in labels:
            for group in {"all", *item.subgroups}:
                for metric, matched in measures.items():
                    row = (metric, label, group)
                    totals[row] += 1
                    numerators[row] += matched
                    patients[row].add(item.patient_key)
    return {row: (totals[row], len(patients[row]), numerators[row]) for row in totals}


def register_freeze(root, model):
    """Enroll the protocol and its eligibility roster before opening outcome measurements."""
    binding = Binding.model_validate(model["artifact_bundle"].get("strict_targets"))
    protocol = _read(root, binding.protocol, Protocol)
    _check_protocol(model, protocol)
    _benchmark(root, model, protocol)
    path = _receipt_path(root, protocol.scope)
    if path.exists():
        return _receipt(root, protocol, binding)
    if binding.evaluation is not None:
        raise GateError("EVIDENCE_REGISTERED_BEFORE_FREEZE")
    receipt = FreezeReceipt(schema_version="medtwin.strict-target-freeze.v1", protocol_sha256=binding.protocol.sha256,
                            registered_at=_now())
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
    try:
        tmp.write_text(receipt.model_dump_json(indent=2), encoding="utf-8")
        try:
            os.link(tmp, path)  # publish complete bytes once, including when two registrations race
        except FileExistsError:
            pass
        return _receipt(root, protocol, binding)
    finally:
        tmp.unlink(missing_ok=True)


def _check_protocol(model, protocol):
    scope = protocol.scope
    if (scope.model_id, scope.task, scope.checkpoint_sha256) != (
        model["model_id"], model["task"], model["artifact_bundle"].get("checkpoint_sha256"),
    ):
        raise GateError("PROTOCOL_MODEL_IDENTITY_MISMATCH")
    keys = {r.key() for r in protocol.metrics}
    if len(keys) != len(protocol.metrics):
        raise GateError("DUPLICATE_METRIC_IDENTITY")
    if protocol.frozen_at > _now():
        raise GateError("PROTOCOL_FREEZE_IN_FUTURE")
    subgroups = set(protocol.subgroups)
    if "all" not in subgroups or len(subgroups) != len(protocol.subgroups) or any(r.subgroup not in subgroups for r in protocol.metrics):
        raise GateError("SUBGROUP_DECLARATION_INVALID")
    declared = {r.key() for r in protocol.metrics if r.required}
    if model["task"] in CLASSIFICATION_TASKS:
        classes = model.get("supported_classes") or []
        if not classes or "all" in classes or len(classes) != len(set(classes)):
            raise GateError("REQUIRED_CLASS_VOCABULARY_UNDEFINED")
    candidates = prospective_requirements(model, protocol.subgroups)
    if not candidates:
        raise GateError("TASK_METRIC_FAMILY_UNDEFINED")
    expected = {(r["metric"], r["class_label"], r["subgroup"]) for r in candidates}
    if not expected.issubset(declared):
        raise GateError("REQUIRED_METRIC_OR_CLASS_OMITTED")
    for r in protocol.metrics:
        if r.metric in {"mae", "rmse"}:
            if r.class_label in {"ejection_fraction", "ejection_fraction_percent"}:
                if r.unit != "percentage points":
                    raise GateError("ENDPOINT_UNIT_MISMATCH")
            else:
                analyte = ANALYTES_BY_NAME.get(r.class_label)
                if analyte and analyte.units and (normalise_unit(r.unit) != r.unit
                        or not re.fullmatch(analyte.units, r.unit, re.IGNORECASE)):
                    raise GateError("ENDPOINT_UNIT_MISMATCH")
        expected_denominator = CONTROL_DENOMINATORS.get(r.metric)
        if expected_denominator and (not r.applicable or r.denominator_type != expected_denominator):
            raise GateError("REFUSAL_DENOMINATOR_REQUIRED")
        if r.key() in expected and r.metric not in ERROR_UNITS and r.direction != "higher":
            raise GateError("INVALID_PERFORMANCE_DIRECTION")


def _evidence_blocker(root, model, protocol, binding, receipt, evaluation, benchmark):
    if evaluation.scope != protocol.scope or evaluation.protocol_sha256 != binding.protocol.sha256:
        raise GateError("EVALUATION_IDENTITY_MISMATCH")
    if not receipt.registered_at < evaluation.first_outcome_access_at <= evaluation.evaluated_at <= _now():
        raise GateError("PROTOCOL_FREEZE_OR_EVALUATION_TIME_INVALID")
    keys = [row.key() for row in evaluation.measurements]
    if len(set(keys)) != len(keys) or not set(keys).issubset({r.key() for r in protocol.metrics if r.applicable}):
        raise GateError("DUPLICATE_OR_UNDECLARED_EVIDENCE_IDENTITY")
    if evaluation.eligibility_annotations_sha256 != protocol.eligibility_annotations_sha256:
        raise GateError("ELIGIBILITY_ANNOTATIONS_MISMATCH")
    if evaluation.inputs_with_unknown_eligibility:
        raise GateError("INPUT_ELIGIBILITY_UNKNOWN")
    measured = {r.key(): r for r in evaluation.measurements}
    for subgroup in protocol.subgroups:
        coverage = measured.get(("coverage", "all", subgroup))
        refusal = measured.get(("incorrect_refusal_rate", "all", subgroup))
        # Both rows count the same eligible inputs; each eligible input is answered or refused (a failure counts as refused).
        if coverage and refusal and coverage.numerator is not None and refusal.numerator is not None:
            if (refusal.support_n != coverage.support_n or refusal.support_patients != coverage.support_patients
                    or coverage.numerator + refusal.numerator != coverage.support_n):
                raise GateError("REFUSAL_COUNTS_INCONSISTENT")
    if evaluation.split_manifest.sha256 != protocol.scope.split_sha256:
        raise GateError("SPLIT_IDENTITY_MISMATCH")
    if evaluation.cohort_kind != "INDEPENDENT_RESEARCH_COHORT" or evaluation.independent_reviewer.casefold() == protocol.owner.casefold():
        return "INDEPENDENT_EVALUATION_REQUIRED"
    if evaluation.split not in {"test", "external_test"} or evaluation.test_exposed or not (
        evaluation.patient_disjoint and evaluation.independent_reference
    ):
        return "INDEPENDENT_EVALUATION_REQUIRED"
    split_path = _path(root, evaluation.split_manifest.path)
    if model_registry._sha256(split_path) != protocol.scope.split_sha256:
        return "SPLIT_MANIFEST_HASH_MISMATCH"
    bundle = model["artifact_bundle"]
    if not bundle.get("checkpoint_path") or model_registry._sha256(_path(root, bundle["checkpoint_path"])) != protocol.scope.checkpoint_sha256:
        return "CHECKPOINT_HASH_MISMATCH"
    rights = [
        {"resource_id": f"{protocol.scope.dataset_id}:dataset", "sha256": evaluation.dataset_sha256},
        {"resource_id": f"{protocol.scope.dataset_id}:annotations", "sha256": evaluation.annotations_sha256},
        {"resource_id": f"{model['model_id']}:weights", "sha256": protocol.scope.checkpoint_sha256},
    ]
    gate = resource_rights.gate_file(root / "rights_registry/resources.json", rights, "research", root,
                                     required_types=("dataset", "annotations", "weights"))
    if not gate["allowed"]:
        return "RESEARCH_RIGHTS_UNVERIFIED"
    expected_counts = _benchmark_counts(benchmark, evaluation)
    for key, row in measured.items():
        if row.metric in CONTROL_BOUNDS and (row.support_n, row.support_patients, row.numerator) != expected_counts.get(key, (0, 0, 0)):
            return "DISPOSITION_BENCHMARK_COUNT_MISMATCH"
        if row.metric == "sensitivity" and model["task"] in CLASSIFICATION_TASKS:
            recall = measured.get(("recall", row.class_label, row.subgroup))
            if recall and (row.support_n, row.support_patients, row.raw_value) != (recall.support_n, recall.support_patients, recall.raw_value):
                return "RECALL_SENSITIVITY_MISMATCH"
    return None


def _score(rule, measured):
    if measured is None:
        return "NOT_RUN", "MEASUREMENT_MISSING"
    if measured.raw_value is None or measured.support_n < rule.minimum_n or measured.support_patients < rule.minimum_patients:
        return "NOT_ESTIMABLE", "ESTIMATE_OR_MINIMUM_SUPPORT_MISSING"
    values = (measured.raw_value, measured.ci_low, measured.ci_high)
    if rule.unit == "fraction" and any(value is not None and not 0 <= value <= 1 for value in values):
        return "BLOCKED", "VALUE_OR_INTERVAL_OUTSIDE_UNIT"
    if rule.metric in ERROR_UNITS and measured.raw_value < 0:
        return "BLOCKED", "NEGATIVE_ERROR_ESTIMATE"
    compare = COMPARE[rule.comparison]
    meets = compare(measured.raw_value, rule.target)
    if rule.metric in CONTROL_DENOMINATORS:
        if measured.numerator is None:
            return "BLOCKED", "REFUSAL_COUNTS_REQUIRED"
        ratio = Decimal(measured.numerator) / Decimal(measured.support_n)
        if abs(measured.raw_value - ratio) > Decimal("1e-12"):
            return "BLOCKED", "REFUSAL_COUNT_MISMATCH"
        target_num, target_den = rule.target.as_integer_ratio()
        meets = meets and compare(measured.numerator * target_den, target_num * measured.support_n)
    if not meets:
        return "TARGET_NOT_MET", None
    adverse_bound = measured.ci_low if rule.direction == "higher" else measured.ci_high
    if adverse_bound is not None and compare(adverse_bound, rule.target):
        return "TARGET_MET_WITH_CI_SUPPORT", None
    return "TARGET_MET_POINT_ESTIMATE", None


NEXT = {
    "BLOCKED": "Resolve the recorded blocker before claiming target achievement.",
    "NOT_RUN": "Obtain the prespecified independent measurement.",
    "NOT_ESTIMABLE": "Review sample support and the prespecified estimation method.",
    "TARGET_NOT_MET": "Investigate the gap on development data.",
    "TARGET_MET_POINT_ESTIMATE": "Report the point estimate and interval limitations.",
    "TARGET_MET_WITH_CI_SUPPORT": "Retain this measurement and its interval with the protocol.",
    "NOT_APPLICABLE_PREDECLARED": "Retain the frozen applicability rationale.",
}


def _rows(protocol, evidence, binding, blocker):
    measurements = {r.key(): r for r in evidence.measurements} if evidence is not None else {}
    rows = []
    for rule in protocol.metrics:
        measured = measurements.get(rule.key())
        if not rule.applicable:
            status, reason = "NOT_APPLICABLE_PREDECLARED", None
        elif blocker:
            status, reason = "BLOCKED", blocker
        else:
            status, reason = _score(rule, measured)
        row = {**rule.model_dump(), **protocol.scope.model_dump(), "protocol_id": protocol.protocol_id,
               "owner": protocol.owner, "protocol_sha256": binding.protocol.sha256, "status": status, "blocker": reason,
               "next_action": NEXT[status], "evidence": binding.evaluation.sha256 if measured is not None else None,
               "raw_value_exact": str(measured.raw_value) if measured and measured.raw_value is not None else None}
        row.update(target=float(rule.target), target_exact=str(rule.target))
        for field in ("ci_low", "ci_high"):
            value = getattr(measured, field, None)
            row[field + "_exact"] = str(value) if value is not None else None
        for field in ("raw_value", "ci_low", "ci_high", "support_n", "support_patients", "numerator"):
            value = getattr(measured, field, None)
            row[field] = float(value) if isinstance(value, Decimal) else value
        rows.append(row)
    return rows


def _counts(rows):
    return {"expected": len(rows), "evaluated": sum(r["raw_value"] is not None for r in rows),
            "passing": sum(r["status"] in PASS for r in rows), "failing": sum(r["status"] == "TARGET_NOT_MET" for r in rows),
            "missing_blocked": sum(r["status"] in {"BLOCKED", "NOT_RUN", "NOT_ESTIMABLE"} for r in rows),
            "not_applicable": sum(r["status"] == "NOT_APPLICABLE_PREDECLARED" for r in rows)}


def _problem(exc):
    return str(exc) if isinstance(exc, GateError) else (
        "ARTIFACT_UNAVAILABLE" if isinstance(exc, OSError) else "TARGET_CONTRACT_INVALID")


def assess_model(root: Path, model: dict) -> dict:
    prospective = prospective_requirements(model, ["all"])
    result = {"model_id": model["model_id"], "display_name": model.get("display_name", model["model_id"]),
              "task": model["task"], "counts": _counts([]), "protocol_sha256": None, "rows": [],
              "prospective_requirements": prospective, "prospective_count": len(prospective),
              "prospective_status": "PROSPECTIVE_SCOPE_REVIEW_REQUIRED" if prospective else "TASK_METRIC_FAMILY_UNDEFINED",
              "point_target_met": False, "ci_supported": False, "status": "BLOCKED",
              "engineering_status": "SEPARATELY_ASSESSED", "release_status": "NO_AUTHORIZATION_FROM_TARGET_GATE"}
    registered = model["artifact_bundle"].get("strict_targets")
    if registered is None:
        return {**result, "blocker": "FROZEN_PROTOCOL_MISSING"}
    try:
        binding = Binding.model_validate(registered)
        protocol = _read(root, binding.protocol, Protocol)
        _check_protocol(model, protocol)
        benchmark = _benchmark(root, model, protocol)
        receipt = _receipt(root, protocol, binding)
    except (OSError, ValueError, RuntimeError) as exc:
        return {**result, "blocker": _problem(exc)}
    evidence, blocker = None, None
    if binding.evaluation is not None:
        try:
            candidate = _read(root, binding.evaluation, Evaluation)
            blocker = _evidence_blocker(root, model, protocol, binding, receipt, candidate, benchmark)
            evidence = candidate
        except (OSError, ValueError, RuntimeError) as exc:
            blocker = _problem(exc)
    rows = _rows(protocol, evidence, binding, blocker)
    required = [r for r in rows if r["required"] and r["applicable"]]
    classes = set(model.get("supported_classes") or ["all"])
    required_scopes = {(label, subgroup) for label in classes for subgroup in protocol.subgroups}
    core = _core_metrics(protocol.scope.task)
    scientific = required_scopes.issubset({(r["class_label"], r["subgroup"]) for r in required if r["metric"] in core})
    # R1: a metric of the task's prospective set may be declared not applicable (with its rationale kept), but then the
    # model cannot meet the strict target: excluding a required metric never turns a weak model into a pass.
    mandatory = {(r["metric"], r["class_label"], r["subgroup"]) for r in prospective_requirements(model, protocol.subgroups)}
    declared_out = [r for r in rows if (r["metric"], r["class_label"], r["subgroup"]) in mandatory and not r["applicable"]]
    point = scientific and not declared_out and all(r["status"] in PASS for r in required)
    ci = point and protocol.ci_scope == "simultaneous_required_metrics" and all(r["status"] == "TARGET_MET_WITH_CI_SUPPORT" for r in required)
    if point:
        status = "ALL_APPLICABLE_TARGETS_MET"
    elif any(r["status"] == "TARGET_NOT_MET" for r in required):
        status = "TARGET_NOT_MET"
    elif declared_out:
        status = "TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE"
        blocker = blocker or "REQUIRED_METRIC_DECLARED_NOT_APPLICABLE"
    else:
        status = "BLOCKED"
    if status == "BLOCKED" and blocker is None:
        blocker = "REQUIRED_EVIDENCE_INCOMPLETE" if scientific else "NO_REQUIRED_APPLICABLE_METRICS"
    provenance = {**protocol.scope.model_dump(), "protocol_id": protocol.protocol_id, "owner": protocol.owner,
                  "eligibility_annotations_sha256": protocol.eligibility_annotations_sha256,
                  "inputs_with_unknown_eligibility": evidence.inputs_with_unknown_eligibility if evidence else None,
                  "registered_at": receipt.registered_at.isoformat(), "evaluation_sha256": binding.evaluation.sha256 if binding.evaluation else None,
                  "evaluated_at": evidence.evaluated_at.isoformat() if evidence else None,
                  "first_outcome_access_at": evidence.first_outcome_access_at.isoformat() if evidence else None,
                  "cohort_kind": evidence.cohort_kind if evidence else None, "split": evidence.split if evidence else None,
                  "independent_reviewer": evidence.independent_reviewer if evidence else None,
                  "test_exposed": evidence.test_exposed if evidence else None, "patient_disjoint": evidence.patient_disjoint if evidence else None,
                  "ci_method": protocol.ci_method, "confidence_level": str(protocol.confidence_level), "ci_scope": protocol.ci_scope}
    return {**result, "protocol_sha256": binding.protocol.sha256, "counts": _counts(rows), "rows": rows, "evidence_provenance": provenance,
            "point_target_met": point, "ci_supported": ci, "status": status, "blocker": blocker}


def historical_metrics(root: Path) -> tuple[dict, str]:
    """Use the immutable legacy ledger; never assign these retrospective measures to a new protocol."""
    records = {}
    try:
        ledger = json.loads((root / "docs/research/MODEL_EVALUATION_LEDGER.json").read_text(encoding="utf-8"))
        for report in ledger["records"]:
            rows = records.setdefault(report["model_id"], [])
            for item in report["metrics"]:
                interval = item["ci95"] or (None, None)
                rows.append({"metric": item["name"], "raw_value": item["raw"], "source": item["source"],
                             "report": report["file"], "report_sha256": report["source_sha256"],
                             "historical_status": report["status"], "support": item["support"],
                             "ci_low": interval[0], "ci_high": interval[1]})
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return {}, "HISTORICAL_LEDGER_UNAVAILABLE"
    return records, "RECORDED_HISTORICAL_SUMMARY"


def catalogue(*, details=False, model_id=None):
    models = model_registry._load_registry()["models"]
    root = model_registry.PROJECT_ROOT
    if details:
        history, history_status = historical_metrics(root)
    results = []
    for model in models:
        if model_id is not None and model["model_id"] != model_id:
            continue
        item = assess_model(root, model)
        if details:
            item.update(historical_metrics=history.get(model["model_id"], []), historical_source_status=history_status)
        else:
            item.pop("rows")
            item.pop("prospective_requirements")
        results.append(item)
    return {"schema_version": "medtwin.strict-target-ledger.v1", "models": results, "summary": {
        "models": len(results), "frozen_protocols": sum(bool(r["protocol_sha256"]) for r in results),
        "point_target_met": sum(r["point_target_met"] for r in results), "ci_supported": sum(r["ci_supported"] for r in results),
        "prospective_count": sum(r["prospective_count"] for r in results),
    }}
