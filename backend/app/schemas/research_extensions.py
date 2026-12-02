"""Bounded contracts for the research operating workbench."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,96}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Number = Annotated[float, Field(allow_inf_nan=False)]


class Work(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    title: str = Field(min_length=3, max_length=160)
    parent_ids: list[str] = Field(default_factory=list, max_length=20)


class RegionAnnotation(Work):
    kind: Literal["region_annotation"]
    source_id: int = Field(gt=0)
    source_sha256: SHA
    view: Literal["raster", "document_page", "native_slice"]
    page: int = Field(1, ge=1, le=250)
    axis: Literal["axial", "coronal", "sagittal"] = "axial"
    slice_index: int = Field(0, ge=0, le=100000)
    label: str = Field(min_length=1, max_length=96)
    points: list[list[Number]] = Field(min_length=3, max_length=256)
    source_width: int = Field(ge=1, le=20000)
    source_height: int = Field(ge=1, le=20000)
    independent_of_model_attested: bool = False

    @model_validator(mode="after")
    def coordinates(self):
        if any(len(p) != 2 or any(not 0 <= v <= 1 for v in p) for p in self.points):
            raise ValueError("NORMALIZED_TWO_DIMENSIONAL_POINTS_REQUIRED")
        return self


class AnnotationAdjudication(Work):
    kind: Literal["annotation_adjudication"]
    annotation_ids: list[str] = Field(min_length=2, max_length=2)
    selected_id: str
    rationale: str = Field(min_length=3, max_length=2000)


class CohortRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    subject: Token
    study: Token
    source_sha256: SHA
    site: Token
    modality: Token
    acquisition: Token = "unspecified"
    partition: Literal["development", "validation", "test", "external_test"] = "development"
    label: Literal[0, 1] | None = None
    quality: Number | None = Field(None, ge=0, le=1)
    refused: bool = False
    exposed_to_development: bool = False


class CohortDefinition(Work):
    kind: Literal["cohort_definition"]
    source_ids: list[int] = Field(default_factory=list, max_length=200)
    rows: list[CohortRow] = Field(min_length=1, max_length=500)
    modalities: list[Token] = Field(default_factory=list, max_length=20)
    sites: list[Token] = Field(default_factory=list, max_length=50)
    required_fields: list[Literal["label", "quality"]] = Field(default_factory=list, max_length=2)
    minimum_quality: Number = Field(0, ge=0, le=1)
    minimum_studies_per_subject: int = Field(1, ge=1, le=100)
    split_policy: Literal["provided", "patient_hash"] = "provided"
    validation_fraction: Number = Field(.15, ge=0, le=.4)
    test_fraction: Number = Field(.15, ge=0, le=.4)
    seed: int = Field(20261117, ge=0, le=2147483647)
    deidentified_attested: bool


class DriftEvaluation(Work):
    kind: Literal["drift_evaluation"]
    baseline_id: str
    current_id: str
    psi_threshold: Number = Field(.2, gt=0, le=10)
    refusal_change_threshold: Number = Field(.1, gt=0, le=1)


class PairedPrediction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    subject: Token
    study: Token
    prediction_a: Literal[0, 1] | None
    prediction_b: Literal[0, 1] | None


class ExperimentComparison(Work):
    kind: Literal["experiment_comparison"]
    cohort_id: str
    candidate_a_id: str
    candidate_b_id: str
    rows: list[PairedPrediction] = Field(min_length=1, max_length=500)


class HospitalSandbox(Work):
    kind: Literal["hospital_sandbox"]
    format: Literal["FHIR_R4", "HL7_V2"]
    message: str = Field(min_length=3, max_length=131072)
    subject_mapping_confirmed: bool
    deidentified_attested: bool


class ReviewedReturn(Work):
    kind: Literal["hospital_return"]
    measurement_ids: list[int] = Field(min_length=1, max_length=100)


class StudyPackage(Work):
    kind: Literal["study_package"]
    record_ids: list[str] = Field(min_length=1, max_length=50)
    export_scope: Literal["aggregate_only", "private_full"] = "aggregate_only"
    require_signature: bool = False
