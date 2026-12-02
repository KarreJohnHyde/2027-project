"""Source-bound field evaluation. Declared reference origin is not independent certification."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
import hashlib
import json
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,96}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class FieldValue(Strict):
    field_key: Token  # A schema-defined key/occurrence, fixed before predictions are inspected.
    page: int = Field(ge=1, le=250, strict=True)
    value: str = Field(max_length=64, min_length=1)
    unit: str = Field(max_length=32)
    operator: Literal["=", "<", ">", "<=", ">="] = "="
    assertion: Literal["AFFIRMED", "NEGATED", "UNCERTAIN"] = "AFFIRMED"
    temporality: Literal["CURRENT", "HISTORICAL", "UNKNOWN"] = "UNKNOWN"
    bbox: tuple[float, float, float, float] | None = None
    analyte_key: Token | None = None
    reference_low: str | None = Field(None, max_length=64)
    reference_high: str | None = Field(None, max_length=64)
    documented_flag: str | None = Field(None, max_length=32)
    specimen: str | None = Field(None, max_length=64)
    collection_date: str | None = Field(None, max_length=32)

    @field_validator("value", "reference_low", "reference_high")
    @classmethod
    def finite_decimal(cls, value):
        if value is None: return value
        try: number = Decimal(value)
        except InvalidOperation as exc: raise ValueError("FINITE_DECIMAL_REQUIRED") from exc
        if not number.is_finite() or abs(number) > Decimal("1e30"):
            raise ValueError("FINITE_DECIMAL_REQUIRED")
        return value

    @field_validator("bbox", mode="before")
    @classmethod
    def normalized_box(cls, box):
        if box is not None and (not isinstance(box,(list,tuple)) or len(box)!=4 or any(type(v) not in (int,float) for v in box)):
            raise ValueError("NUMERIC_SOURCE_BOX_REQUIRED")
        if box is not None and (not all(0 <= v <= 1 for v in box) or not box[0] < box[2] or not box[1] < box[3]):
            raise ValueError("NORMALIZED_SOURCE_BOX_REQUIRED")
        return box


class Document(Strict):
    document_id: Token
    source_sha256: SHA
    subject_group: Token
    site: Token
    split: Literal["development", "validation", "test", "external_test"]
    pages: int = Field(ge=1, le=250, strict=True)
    source_type: Literal["PRIMARY_DOCUMENT", "SOFTWARE_SCREEN_CAPTURE"]
    fields: list[FieldValue] = Field(max_length=2000)

    @model_validator(mode="after")
    def unique_keys(self):
        keys = [(field.page, field.field_key) for field in self.fields]
        if len(set(keys)) != len(keys) or any(field.page > self.pages for field in self.fields):
            raise ValueError("DUPLICATE_OR_OUT_OF_RANGE_SOURCE_FIELD")
        return self


class Artifact(Strict):
    schema_version: Literal["medtwin.document-fields.v1", "medtwin.document-fields.v2"]
    matching_policy: Literal["frozen_field_keys", "analyte_source_geometry"] = "frozen_field_keys"
    role: Literal["gold", "prediction"]
    evidence_kind: Literal["SYNTHETIC_SOFTWARE_TEST", "DECLARED_DEIDENTIFIED_RESEARCH"]
    dataset_id: Token
    dataset_version: Token
    producer_id: Token
    reviewer_ids: list[Token] = Field(default_factory=list, max_length=10)
    documents: list[Document] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def versioned_policy(self):
        if self.schema_version.endswith("v1") and self.matching_policy != "frozen_field_keys":
            raise ValueError("GEOMETRY_POLICY_REQUIRES_VERSION_TWO")
        return self


def _ratio(a, b): return round(a/b, 6) if b else None


def _unit(value):
    return " ".join(unicodedata.normalize("NFKC", value).replace("μ", "u").split())


def _iou(a, b):
    intersection = max(0, min(a[2], b[2])-max(a[0], b[0]))*max(0, min(a[3], b[3])-max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection
    return intersection/union


def _spatial_pairs(reference, candidate):
    """Assign by analyte/page and source boxes only. Never inspect measured values."""
    from collections import defaultdict
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    grouped_a, grouped_b = defaultdict(list), defaultdict(list)
    for row, groups in [(reference,grouped_a),(candidate,grouped_b)]:
        for item in row:
            if not item.analyte_key: raise ValueError("ANALYTE_IDENTITY_REQUIRED_FOR_GEOMETRY_MATCHING")
            groups[(item.page,item.analyte_key)].append(item)
    pairs=[]
    for key in grouped_a.keys() & grouped_b.keys():
        a,b=grouped_a[key],grouped_b[key]
        if len(a)==len(b)==1:
            if a[0].bbox is None or b[0].bbox is None or _iou(a[0].bbox,b[0].bbox)>=.1: pairs.append((a[0],b[0]))
            continue
        if max(len(a),len(b))>250: raise ValueError("REPEATED_FIELD_ASSIGNMENT_LIMIT")
        if any(r.bbox is None for r in a+b): raise ValueError("REPEATED_ANALYTE_SOURCE_BOXES_REQUIRED")
        matrix=np.array([[_iou(x.bbox,y.bbox) for y in b] for x in a])
        if any(np.count_nonzero(abs(row-row.max())<1e-12)>1 and row.max()>=.1 for row in matrix):
            raise ValueError("AMBIGUOUS_REPEATED_FIELD_GEOMETRY")
        ii,jj=linear_sum_assignment(-matrix)
        pairs.extend((a[i],b[j]) for i,j in zip(ii,jj) if matrix[i,j]>=.1)
    return pairs


def evaluate(gold: Artifact, prediction: Artifact) -> dict:
    if gold.role != "gold" or prediction.role != "prediction": raise ValueError("ARTIFACT_ROLE_MISMATCH")
    if (gold.schema_version,gold.matching_policy)!=(prediction.schema_version,prediction.matching_policy):
        raise ValueError("EVALUATOR_POLICY_VERSION_MISMATCH")
    if (gold.dataset_id, gold.dataset_version, gold.evidence_kind) != (prediction.dataset_id, prediction.dataset_version, prediction.evidence_kind):
        raise ValueError("DATASET_IDENTITY_MISMATCH")
    if gold.evidence_kind != "SYNTHETIC_SOFTWARE_TEST" and (not gold.reviewer_ids or prediction.producer_id in gold.reviewer_ids):
        raise ValueError("DISTINCT_DECLARED_REFERENCE_REVIEWERS_REQUIRED")
    sources = {doc.document_id: doc for doc in gold.documents}
    predicted = {doc.document_id: doc for doc in prediction.documents}
    if len(sources) != len(gold.documents) or len(predicted) != len(prediction.documents) or sources.keys() != predicted.keys():
        raise ValueError("SOURCE_DOCUMENT_SET_MISMATCH")
    if sum(len(doc.fields) for doc in gold.documents + prediction.documents) > 20000:
        raise ValueError("TOTAL_FIELD_BUDGET_EXCEEDED")
    group_splits: dict[str, set] = {}
    site_splits: dict[str, set] = {}
    hashes = set()
    for identity, doc in sources.items():
        other = predicted[identity]
        if (doc.source_sha256, doc.subject_group, doc.site, doc.split, doc.pages, doc.source_type) != (other.source_sha256, other.subject_group, other.site, other.split, other.pages, other.source_type):
            raise ValueError("SOURCE_MANIFEST_MISMATCH")
        if doc.source_sha256 in hashes: raise ValueError("DUPLICATE_SOURCE_BYTES")
        hashes.add(doc.source_sha256)
        group_splits.setdefault(doc.subject_group, set()).add(doc.split)
        site_splits.setdefault(doc.site, set()).add(doc.split)
        if doc.source_type == "SOFTWARE_SCREEN_CAPTURE" and doc.fields:
            raise ValueError("SOFTWARE_CAPTURE_CANNOT_BE_PRIMARY_GOLD")
    if any(len(splits) > 1 for splits in group_splits.values()): raise ValueError("SUBJECT_SPLIT_LEAKAGE")
    if any("external_test" in splits and len(splits) > 1 for splits in site_splits.values()): raise ValueError("EXTERNAL_SITE_LEAKAGE")
    matched = expected = proposed = joint = screenshots = 0
    scores = {key: 0 for key in ("numeric", "unit", "operator", "assertion", "temporality")}
    version_two=gold.schema_version.endswith("v2")
    if version_two: scores.update({k:0 for k in ("reference_low","reference_high","documented_flag","specimen","collection_date")})
    boxes = []
    evaluated = []
    for doc in gold.documents:
        if doc.split not in {"test", "external_test"}: continue
        evaluated.append(doc)
        reference = {(item.page, item.field_key): item for item in doc.fields}
        candidate = {(item.page, item.field_key): item for item in predicted[doc.document_id].fields}
        expected += len(reference); proposed += len(candidate)
        if doc.source_type == "SOFTWARE_SCREEN_CAPTURE": screenshots += len(candidate)
        pairs = _spatial_pairs(list(reference.values()),list(candidate.values())) if gold.matching_policy=="analyte_source_geometry" else [(reference[k],candidate[k]) for k in reference.keys() & candidate.keys()]
        for a,b in pairs:
            matched += 1
            if version_two:
                from app.services.terminology import normalise_unit
                unit_a,unit_b=normalise_unit(a.unit),normalise_unit(b.unit)
            else: unit_a,unit_b=_unit(a.unit),_unit(b.unit)
            correct = {"numeric": Decimal(a.value) == Decimal(b.value), "unit": unit_a == unit_b,
                       "operator": a.operator == b.operator, "assertion": a.assertion == b.assertion, "temporality": a.temporality == b.temporality}
            if version_two:
                for name in ("reference_low","reference_high"):
                    x,y=getattr(a,name),getattr(b,name)
                    correct[name]=x==y if x is None or y is None else Decimal(x)==Decimal(y)
                for name in ("documented_flag","specimen","collection_date"): correct[name]=getattr(a,name)==getattr(b,name)
            for name, value in correct.items(): scores[name] += value
            joint += all(correct.values())
            if a.bbox is not None and b.bbox is not None: boxes.append(_iou(a.bbox, b.bbox))
    if not evaluated: raise ValueError("HELD_OUT_DOCUMENTS_REQUIRED")
    identity = [{"document_id": d.document_id, "sha256": d.source_sha256, "group": d.subject_group, "site": d.site, "split": d.split} for d in evaluated]
    return {"schema_version": "medtwin.document-field-evaluation.v2" if version_two else "medtwin.document-field-evaluation.v1", "matching_policy":gold.matching_policy,"task": "document_fields", "n": len(evaluated),
            "n_groups": len({d.subject_group for d in evaluated}), "status": "SYNTHETIC_SOFTWARE_TEST" if gold.evidence_kind == "SYNTHETIC_SOFTWARE_TEST" else "DECLARED_REFERENCE_EVALUATION",
            "reference_fields": expected, "predicted_fields": proposed, "matched_fields": matched,
            "presence_precision": _ratio(matched, proposed), "presence_recall": _ratio(matched, expected),
            "joint_correct": joint, "joint_precision": _ratio(joint, proposed), "joint_recall": _ratio(joint, expected),
            "matched_field_accuracy": {key: _ratio(value, matched) for key, value in scores.items()},
            "boxes_compared": len(boxes), "mean_box_iou": _ratio(sum(boxes), len(boxes)),
            "software_capture_false_positives": screenshots, "unmatched_predictions": proposed-matched, "missed_reference_fields": expected-matched,
            "source_manifest_sha256": hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest(),
            "clinical_activation": False, "independent_reference_verified": False,
            "limitations": ["Reference origin and subject/site grouping are declarations requiring independent review.", "Field keys and occurrences must be frozen before prediction review.", "Exact decimals and declared units are compared without inferred medical unit conversions.", "Synthetic or inspected development inputs cannot establish independent clinical accuracy."]}
