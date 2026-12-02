"""Bounded contracts for nine experimental research workflows."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,96}$")]
Finite = Annotated[float, Field(allow_inf_nan=False)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class ImpactRequest(Strict):
    source_id: int | None = Field(None, gt=0)
    review_id: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def one_target(self):
        if (self.source_id is None) == (self.review_id is None):
            raise ValueError("Choose exactly one source or correction")
        return self


class DecisionRequest(Strict):
    decision: Literal["APPROVED", "REJECTED"]
    rationale: str = Field(min_length=3, max_length=2000)


class BaseWork(Strict):
    title: str = Field(min_length=3, max_length=160)
    parent_ids: list[str] = Field(default_factory=list, max_length=20)


class EvidenceSnapshot(BaseWork):
    kind: Literal["evidence_snapshot"]
    source_ids: list[int] = Field(min_length=1, max_length=200)
    purpose: Literal["summary", "comparison", "model_input", "report_export"]
    content_sha256: SHA | None = None
    expected_source_versions: dict[str, SHA] | None = Field(None, max_length=200)


class LearningLabel(BaseWork):
    kind: Literal["learning_label"]
    finding_id: int = Field(gt=0)
    label: str = Field(min_length=1, max_length=128)
    rationale: str = Field(min_length=3, max_length=2000)
    partition: Literal["development", "holdout"] = "development"


class LearningDataset(BaseWork):
    kind: Literal["learning_dataset"]
    label_ids: list[str] = Field(min_length=1, max_length=200)
    version: Token


class LesionObservation(Strict):
    measurement_id: int = Field(gt=0)
    uncertainty_ml: Finite = Field(ge=0, le=100000)


class LesionTrack(BaseWork):
    kind: Literal["lesion_track"]
    organ: Literal["kidney"] = "kidney"
    protocol: str = Field(min_length=3, max_length=96)
    same_lesion_attested: bool
    observations: list[LesionObservation] = Field(min_length=2, max_length=50)


class BinaryOutcome(Strict):
    subject: Token
    subgroup: Token = "unspecified"
    prediction: Literal[0, 1] | None
    outcome: Literal[0, 1] | None
    refused: bool = False

    @model_validator(mode="after")
    def prediction_matches_acceptance(self):
        if self.refused != (self.prediction is None):
            raise ValueError("Refused rows have no prediction; accepted rows require one")
        return self


class ShadowStudy(BaseWork):
    kind: Literal["shadow_study"]
    model_id: Token
    checkpoint_sha256: SHA
    protocol_sha256: SHA
    endpoint: str = Field(min_length=3, max_length=128)
    enrollment_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    minimum_subgroup_size: int = Field(10, ge=5, le=100)
    declared_input_type: Token
    positive_class: str = Field(min_length=1, max_length=128)
    decision_threshold: Finite = Field(0.5, ge=0, le=1)


class ShadowPrediction(BaseWork):
    kind: Literal["shadow_prediction"]
    study_id: str
    source_id: int = Field(gt=0)
    subject: Token
    subgroup: Token = "unspecified"


class ShadowBatch(BaseWork):
    kind: Literal["shadow_batch"]
    study_id: str
    checkpoint_sha256: SHA
    protocol_sha256: SHA
    source_ids: list[int] = Field(min_length=1, max_length=200)
    rows: list[BinaryOutcome] = Field(min_length=1, max_length=2000)
    enrolled_after_freeze_attested: bool
    independent_outcomes_attested: bool


class ShadowOutcome(Strict):
    subject: Token
    outcome: Literal[0, 1]


class ShadowOutcomes(BaseWork):
    kind: Literal["shadow_outcomes"]
    batch_id: str
    source_ids: list[int] = Field(min_length=1, max_length=200)
    rows: list[ShadowOutcome] = Field(min_length=1, max_length=2000)


class DisagreementInvestigation(BaseWork):
    kind: Literal["disagreement"]
    node_ids: list[str] = Field(min_length=2, max_length=20)
    assessment: Literal["unresolved", "different_dates", "different_anatomy", "incompatible_units", "applicability", "source_error"]
    rationale: str = Field(min_length=3, max_length=2000)


class ExperimentProtocol(BaseWork):
    kind: Literal["experiment_protocol"]
    cohort_id: str | None = None
    model_id: Token
    dataset_manifest_sha256: SHA
    split_manifest_sha256: SHA
    preprocessing_sha256: SHA
    code_sha256: SHA
    recipe_sha256: SHA
    seed: int = Field(ge=0, le=2**31-1)
    maximum_gpu_hours: Finite = Field(gt=0, le=1000)
    maximum_memory_gb: Finite = Field(gt=0, le=1024)
    selection_metric: Literal["tumour_dice", "macro_f1", "mae"]
    acceptance_threshold: Finite = Field(ge=0)
    rights_review_reference: str = Field(min_length=3, max_length=160)


class ExperimentRun(BaseWork):
    kind: Literal["experiment_run"]
    protocol_id: str
    state: Literal["completed", "failed", "cancelled"]
    checkpoint_sha256: SHA | None = None
    evaluation_sha256: SHA
    split_manifest_sha256: SHA
    preprocessing_sha256: SHA
    metric: Finite | None = Field(None, ge=0)
    gpu_hours: Finite = Field(ge=0, le=1000)
    peak_memory_gb: Finite = Field(ge=0, le=1024)
    partition: Literal["validation", "test"] = "validation"
    failure_reason: str | None = Field(None, max_length=500)


class NetworkProtocol(BaseWork):
    kind: Literal["network_protocol"]
    checkpoint_sha256: SHA
    protocol_sha256: SHA
    minimum_cell_size: int = Field(10, ge=5, le=100)
    site_keys: dict[Token, Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]] = Field(min_length=1, max_length=50)


class SiteAggregate(Strict):
    schema_version: Literal["medtwin.site-aggregate.v1"]
    network_id: str
    site_id: Token
    checkpoint_sha256: SHA
    protocol_sha256: SHA
    true_positive: int = Field(ge=0, le=10000000)
    true_negative: int = Field(ge=0, le=10000000)
    false_positive: int = Field(ge=0, le=10000000)
    false_negative: int = Field(ge=0, le=10000000)
    refused: int = Field(ge=0, le=10000000)


class NetworkResult(BaseWork):
    kind: Literal["network_result"]
    aggregate: SiteAggregate
    signature: str = Field(pattern=r"^[a-f0-9]{128}$")


class DynamicTwin(BaseWork):
    kind: Literal["dynamic_twin"]
    organ: Literal["kidney"] = "kidney"
    measurement_ids: list[int] = Field(min_length=6, max_length=200)
    holdout_count: int = Field(2, ge=2, le=50)
    same_protocol_attested: bool


class TrialProtocol(BaseWork):
    kind: Literal["trial_protocol"]
    population: str = Field(min_length=3, max_length=500)
    eligibility: str = Field(min_length=3, max_length=500)
    time_zero: str = Field(min_length=3, max_length=500)
    intervention: str = Field(min_length=3, max_length=256)
    comparator: str = Field(min_length=3, max_length=256)
    outcome: str = Field(min_length=3, max_length=256)
    confounders: list[Token] = Field(min_length=1, max_length=50)
    horizon_days: int = Field(ge=1, le=3650)
    propensity_floor: Finite = Field(0.05, ge=0.01, le=0.25)


class TrialRow(Strict):
    subject: Token
    treatment: Literal[0, 1]
    outcome: Literal[0, 1]
    propensity: Finite = Field(gt=0, lt=1)
    followup_days: int = Field(ge=1, le=3650)
    time_zero_aligned: bool
    # Optional baseline values of the protocol's declared confounders (number = continuous, token = category,
    # null = missing; never imputed), used only for the covariate-balance diagnostics.
    covariates: dict[Token, Finite | Token | None] | None = Field(default=None, max_length=50)


class TrialAnalysis(BaseWork):
    kind: Literal["trial_analysis"]
    protocol_id: str
    source_ids: list[int] = Field(min_length=1, max_length=200)
    rows: list[TrialRow] = Field(min_length=10, max_length=2000)
    confounders_measured_before_treatment_attested: bool


from app.schemas.research_extensions import (RegionAnnotation, AnnotationAdjudication, CohortDefinition, DriftEvaluation,
    ExperimentComparison, HospitalSandbox, ReviewedReturn, StudyPackage)

WorkRequest = Annotated[RegionAnnotation | AnnotationAdjudication | CohortDefinition | DriftEvaluation |
    ExperimentComparison | HospitalSandbox | ReviewedReturn | StudyPackage | EvidenceSnapshot | LearningLabel | LearningDataset | LesionTrack | ShadowStudy | ShadowBatch |
    ShadowPrediction | ShadowOutcomes | DisagreementInvestigation | ExperimentProtocol | ExperimentRun | NetworkProtocol | NetworkResult | DynamicTwin |
    TrialProtocol | TrialAnalysis, Field(discriminator="kind")]
