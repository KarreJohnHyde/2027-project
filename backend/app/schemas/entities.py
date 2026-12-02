"""
Pydantic schemas for request validation and response serialization.
Strict type validation, safety guarantees, and complete metadata.
"""

from datetime import datetime
from typing import Annotated, Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field, ConfigDict, FiniteFloat, field_validator, model_validator
from app.models.entities import (
    EvidenceStatus,
    ModalityType,
    RepresentationLevel,
    UserRole,
    VerificationStatus,
)
from app.services.registration_limits import COORDINATE_ABS_LIMIT_MM

RegistrationCoordinate = Annotated[FiniteFloat, Field(ge=-COORDINATE_ABS_LIMIT_MM, le=COORDINATE_ABS_LIMIT_MM)]


# ---------------- Auth Schemas ----------------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int
    username: str
    role: UserRole
    verification_status: VerificationStatus


class VisitorEntry(BaseModel):
    """The entry page: who is using MedTwin. Name and role are required; age and gender are optional. Self-reported;
    nothing here grants or limits access, and nothing here identifies a returning person (the browser session does).
    The role is one of the clinical roles, specialties and departments in app/schemas/entry_roles.py."""
    name: str = Field(..., min_length=1, max_length=80)
    age: Optional[int] = Field(default=None, ge=0, le=120)
    gender: Optional[Literal["female", "male", "other", "prefer_not_to_say"]] = None
    role: str = Field(..., min_length=1, max_length=64)

    model_config = ConfigDict(extra="forbid")

    @field_validator("role")
    @classmethod
    def _known_role(cls, value: str) -> str:
        from app.schemas.entry_roles import ENTRY_ROLES, LEGACY_ENTRY_ROLES

        if value not in ENTRY_ROLES and value not in LEGACY_ENTRY_ROLES:
            raise ValueError("Choose a role from the list.")
        return value

    @field_validator("name")
    @classmethod
    def _name_has_text(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Enter your name.")
        return value


class VisitorSession(Token):
    expires_at: datetime


class GuestSession(Token):
    """A temporary demo sign-in and the synthetic case created for it."""
    case_id: int
    expires_at: datetime


class SignInLinkRedeem(BaseModel):
    """A one-time sign-in link's code (from the part of the link after #link=)."""
    code: str = Field(..., min_length=16, max_length=128)

    model_config = ConfigDict(extra="forbid")


class BrowserSessionInfo(BaseModel):
    """What the browser learns about its own session; the token itself stays in the HttpOnly cookie."""
    kind: Literal["VISITOR", "GUEST", "ACCOUNT"]
    expires_at: datetime
    rotated: bool = False


class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[UserRole] = None
    verification_status: Optional[VerificationStatus] = None


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: str = Field(..., min_length=5, max_length=128, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(..., min_length=6)
    full_name: Optional[str] = None
    requested_role: Literal[
        "standard_user",
        "patient",
        "medical_staff",
        "nurse",
        "lab_expert",
        "doctor",
        "surgeon",
        "department_expert",
        "researcher",
    ] = "standard_user"
    requested_department: Optional[Literal[
        "anesthesiology",
        "cardiology",
        "cardiothoracic_surgery",
        "dermatology",
        "emergency_medicine",
        "endocrinology",
        "family_medicine",
        "gastroenterology",
        "general_surgery",
        "hematology",
        "infectious_disease",
        "internal_medicine",
        "laboratory_medicine",
        "nephrology",
        "neurology",
        "neurosurgery",
        "obstetrics_gynecology",
        "oncology",
        "ophthalmology",
        "orthopedic_surgery",
        "otolaryngology",
        "pediatrics",
        "psychiatry",
        "pulmonology",
        "radiology",
        "rehabilitation_medicine",
        "urology",
        "other",
    ]] = None
    requested_department_other: Optional[str] = Field(default=None, max_length=100)

    # Requested profiles are recorded for provisioning, never used as permissions.
    # Reject unexpected fields instead of silently suggesting they are honored.
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_requested_department(self):
        department_roles = {"doctor", "surgeon", "department_expert"}
        if self.requested_role in department_roles and self.requested_department is None:
            raise ValueError("Select a hospital department for this requested profile.")
        if self.requested_role not in department_roles and (
            self.requested_department is not None or self.requested_department_other is not None
        ):
            raise ValueError("A department can only be requested for doctor, surgeon, or department expert profiles.")
        if self.requested_department == "other" and not (self.requested_department_other or "").strip():
            raise ValueError("Enter the name of the other department.")
        if self.requested_department != "other" and self.requested_department_other is not None:
            raise ValueError("Only provide a department name when Other department is selected.")
        if self.requested_department_other is not None:
            self.requested_department_other = self.requested_department_other.strip()
        return self


class UserLogin(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    full_name: Optional[str]
    role: UserRole
    verification_status: VerificationStatus
    is_active: bool
    is_guest: bool = False
    is_visitor: bool = False
    age: Optional[int] = None
    gender: Optional[str] = None
    stated_role: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------- Case & Examination Schemas ----------------
class ExaminationCreate(BaseModel):
    exam_date: datetime
    modality: ModalityType
    clinical_indication: Optional[str] = None


class ExaminationResponse(BaseModel):
    id: int
    case_id: int
    exam_date: datetime
    modality: ModalityType
    clinical_indication: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CaseCreate(BaseModel):
    pseudonymous_id: str = Field(..., min_length=3, max_length=64)
    patient_ref: Optional[str] = None
    description: Optional[str] = None
    examinations: Optional[List[ExaminationCreate]] = None


class CaseResponse(BaseModel):
    id: int
    pseudonymous_id: str
    patient_ref: Optional[str]
    description: Optional[str]
    created_by_id: Optional[int]
    created_at: datetime
    updated_at: datetime
    examinations: List[ExaminationResponse] = []

    model_config = ConfigDict(from_attributes=True)


# ---------------- Uploaded File Schemas ----------------
class FileUploadResponse(BaseModel):
    id: int
    case_id: int
    examination_id: Optional[int]
    filename: str
    file_hash: str
    file_size_bytes: int
    mime_type: str
    modality: ModalityType
    is_associated: bool
    association_notes: Optional[str]
    version_number: int = 1
    supersedes_file_id: Optional[int] = None
    superseded_by_file_id: Optional[int] = None
    withdrawn_at: Optional[datetime] = None
    withdrawal_reason: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FileWithdrawal(BaseModel):
    reason: str = Field(..., min_length=3, max_length=256)

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------- Finding & Report Statements ----------------
class ClinicalStatementResponse(BaseModel):
    id: int
    entity: str
    negation: str
    temporality: str
    source_span: str

    model_config = ConfigDict(from_attributes=True)


class FindingResponse(BaseModel):
    id: int
    inference_run_id: Optional[int]
    case_id: int
    modality: ModalityType
    category: str
    label: str
    raw_confidence: Optional[float]
    calibrated_confidence: Optional[float]
    calibration_status: str
    visual_explanation_path: Optional[str]
    explanation_type: Optional[str]
    representation_level: RepresentationLevel
    anatomical_region: Optional[str]
    mapping_status: str
    tre_score: Optional[float]
    tre_threshold: Optional[float]
    evidence_provenance: Optional[Dict[str, Any]]
    review_status: EvidenceStatus
    failure_reason: Optional[str]
    is_demo: bool
    created_at: datetime
    report_statements: List[ClinicalStatementResponse] = []
    recorded_representation_level: Optional[RepresentationLevel] = None
    recorded_anatomical_region: Optional[str] = None
    recorded_mapping_status: Optional[str] = None
    recorded_tre_score: Optional[float] = None
    recorded_tre_threshold: Optional[float] = None
    independent_reference_status: str = "UNVALIDATED"

    @field_validator("evidence_provenance")
    @classmethod
    def project_current_output(cls, provenance):
        from app.services.report_alignment import current_comparison_provenance
        return current_comparison_provenance(provenance)

    @model_validator(mode="after")
    def protect_unvalidated_patient_mapping(self):
        from app.services.registration_authority import public_mapping_state
        first_projection = self.recorded_representation_level is None
        recorded = self.recorded_representation_level or self.representation_level
        region = self.recorded_anatomical_region if self.recorded_representation_level is not None else self.anatomical_region
        status = self.recorded_mapping_status or self.mapping_status
        state = public_mapping_state(recorded, region, status)
        self.representation_level = RepresentationLevel(state["representation_level"])
        self.anatomical_region = state["anatomical_region"]
        self.mapping_status = state["mapping_status"]
        self.recorded_representation_level = RepresentationLevel(state["recorded_representation_level"])
        self.recorded_anatomical_region = state["recorded_anatomical_region"]
        self.recorded_mapping_status = state["recorded_mapping_status"]
        self.independent_reference_status = state["independent_reference_status"]
        if first_projection:
            self.recorded_tre_score = self.tre_score
            self.recorded_tre_threshold = self.tre_threshold
        if recorded != RepresentationLevel.L1_GENERIC:
            self.tre_score = None
            self.tre_threshold = None
        return self

    model_config = ConfigDict(from_attributes=True)


class AnalysisJobFindingSummary(BaseModel):
    id: int
    modality: ModalityType
    category: str
    label: str
    raw_confidence: Optional[float]
    calibrated_confidence: Optional[float]
    review_status: EvidenceStatus
    failure_reason: Optional[str]

    model_config = ConfigDict(from_attributes=True)


class AnalysisJobResponse(BaseModel):
    id: int
    case_id: int
    upload_id: int
    status: EvidenceStatus
    modality: ModalityType
    model_name: str
    model_version: str
    preprocessing_version: str
    execution_time_ms: Optional[float]
    error_message: Optional[str]
    started_at: datetime
    completed_at: Optional[datetime]
    findings: List[AnalysisJobFindingSummary] = Field(default_factory=list)



# ---------------- Fusion Schemas ----------------
class FusionRequest(BaseModel):
    case_id: int


class FusionResponse(BaseModel):
    id: Optional[int] = None
    case_id: int
    modality_mask: Dict[str, int]
    active_modalities_count: int
    gated_weights: Optional[Dict[str, float]] = None
    fused_status: EvidenceStatus
    fused_prediction: Optional[Dict[str, Any]] = None
    evidence_synthesis: Optional[Dict[str, Any]] = None
    paired_data_validated: bool
    abstention_reason: Optional[str] = None
    notice: str = "RESEARCH ONLY. NOT A DIAGNOSTIC PREDICTION."


# ---------------- Concordance Schemas ----------------
class ConcordanceCheckRequest(BaseModel):
    case_id: int


class ConcordanceItemResponse(BaseModel):
    id: Optional[int]
    report_statement_id: int
    model_finding_id: int
    model_run_id: int
    examination_id: int
    report_upload_id: int
    model_upload_id: int
    report_page: Optional[int]
    report_quote: str
    model_id: str
    model_reading: str
    score: float
    finding_category: str
    report_entity: str
    report_status: str
    model_label: str
    is_discordant: bool
    review_flag: str
    notes: Optional[str]
    neither_source_overwritten: bool

    model_config = ConfigDict(from_attributes=True)


class ConcordanceResponse(BaseModel):
    case_id: int
    truncated: bool = False
    total_comparisons: int
    discordant_count: int
    items: List[ConcordanceItemResponse] = []
    notice: str = "Report concordance flags disagreements for human review. Neither source is overwritten."


# ---------------- Anatomical Mapping Schemas ----------------
class RegistrationGateCheck(BaseModel):
    finding_id: int = Field(gt=0)
    coordinate_frame: str = Field(default="Blender_Model_M_To_Anatomy_A",min_length=3,max_length=128)
    landmarks_source: List[List[RegistrationCoordinate]] = Field(default_factory=list,max_length=300)
    landmarks_target: List[List[RegistrationCoordinate]] = Field(default_factory=list,max_length=300)
    threshold_mm: Optional[FiniteFloat] = Field(default=5.0,gt=0,le=50)
    # Approval permits coordinate review; real reference evidence is still absent.
    manifest_id: Optional[int] = Field(default=None,gt=0)

    @field_validator("landmarks_source","landmarks_target")
    @classmethod
    def three_coordinates(cls,points):
        if any(len(point)!=3 for point in points):
            raise ValueError("Every landmark requires exactly three finite coordinates")
        return points

    model_config = ConfigDict(extra="forbid")


class AnatomicalAssetResponse(BaseModel):
    id: int
    name: str
    system_name: str
    asset_path: str
    format: str
    representation_level: RepresentationLevel
    is_available: bool
    notes: Optional[str]

    model_config = ConfigDict(from_attributes=True)


class RegistrationResponse(BaseModel):
    finding_id: int
    coordinate_frame: str
    transform_matrix: Optional[List[List[float]]]
    held_out_landmarks_count: int
    tre_error: Optional[float]
    tre_threshold: float
    passed_gate: bool
    representation_level: RepresentationLevel
    assigned_region: Optional[str]
    mapping_status: str
    explanatory_reason: str
    registration_quality_passed: bool = False
    mathematics_only: bool = True
    independent_reference_status: str = "UNVALIDATED"
    tre_unit_status: str = "DECLARED_MM_NOT_SOURCE_VERIFIED"
    tre_median: Optional[float] = None
    tre_p95: Optional[float] = None
    outlier_fraction: Optional[float] = None
    numerical_round_trip_error: Optional[float] = None
    evaluation_id: Optional[int] = None


class RegistrationEvaluationResponse(BaseModel):
    id: int
    finding_id: int
    mapping_id: int
    source_manifest_id: Optional[int]
    action: str
    payload: Dict[str,Any]
    created_by_id: Optional[int]
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class RegistrationHistoryResponse(BaseModel):
    finding_id: int
    evaluations: List[RegistrationEvaluationResponse]
    next_before_id: Optional[int] = None
    clinical_mapping_enabled: Literal[False] = False
    independent_reference_status: Literal["UNVALIDATED"] = "UNVALIDATED"
    notice: str


# ---------------- Forecasting Schemas ----------------
class ForecastRequest(BaseModel):
    case_id: int
    target_metric: str = "Joint Space Width"
    unit: str = "mm"
    horizon_days: int = Field(default=180, ge=1, le=3650)
    method: Literal["eligibility_only", "persistence", "linear"] = "eligibility_only"
    same_patient_confirmed: bool = False


class ForecastResponse(BaseModel):
    id: Optional[int] = None
    case_id: int
    target_metric: str
    unit: str
    horizon_days: int
    observations_count: int
    predicted_value: Optional[float]
    baseline_persistence: Optional[float]
    baseline_linear: Optional[float]
    mae_estimate: Optional[float]
    rmse_estimate: Optional[float]
    eligibility_status: EvidenceStatus
    data_eligibility: Optional[str] = None
    ineligibility_reason: Optional[str]
    chronological_series: List[Dict[str, Any]] = []
    baseline_analysis: Optional[Dict[str, Any]] = None
    notice: str = "EXPERIMENTAL ESTIMATE ONLY. NOT A MEDICAL PREDICTION."


# ---------------- Review & Audit Schemas ----------------
class EntityCorrection(BaseModel):
    """A proposed amendment to one extracted statement; source text is immutable."""

    target_statement_id: int = Field(..., gt=0, strict=True)
    action: Literal["AMEND", "REMOVE"]
    corrected_entity: Optional[str] = Field(default=None, min_length=1, max_length=128)
    corrected_assertion: Optional[Literal["AFFIRMED", "NEGATED"]] = None
    corrected_temporality: Optional[Literal["CURRENT", "HISTORICAL", "FUTURE", "UNSPECIFIED"]] = None
    corrected_certainty: Optional[Literal["CERTAIN", "UNCERTAIN", "HYPOTHETICAL", "UNSPECIFIED"]] = None
    corrected_anatomical_site: Optional[str] = Field(default=None, min_length=1, max_length=128)
    corrected_laterality: Optional[Literal["LEFT", "RIGHT", "BILATERAL", "MIDLINE", "UNSPECIFIED"]] = None

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    @model_validator(mode="after")
    def validate_change(self):
        amended_values = (
            self.corrected_entity,
            self.corrected_assertion,
            self.corrected_temporality,
            self.corrected_certainty,
            self.corrected_anatomical_site,
            self.corrected_laterality,
        )
        if self.action == "AMEND" and not any(value is not None for value in amended_values):
            raise ValueError("AMEND requires at least one corrected entity field.")
        if self.action == "REMOVE" and any(value is not None for value in amended_values):
            raise ValueError("REMOVE cannot include corrected entity fields.")
        return self


class MeasurementCorrection(BaseModel):
    """A proposed amendment to one extracted measurement; it is never applied automatically."""

    target_measurement_id: int = Field(..., gt=0, strict=True)
    action: Literal["AMEND", "REMOVE"]
    corrected_display_name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    corrected_value: Optional[float] = Field(default=None, ge=-1e15, le=1e15)
    corrected_result_operator: Optional[Literal["=", "<", ">", "<=", ">="]] = None
    corrected_unit: Optional[str] = Field(default=None, min_length=1, max_length=32)
    corrected_reference_low: Optional[float] = Field(default=None, ge=-1e15, le=1e15)
    corrected_reference_high: Optional[float] = Field(default=None, ge=-1e15, le=1e15)
    corrected_specimen: Optional[str] = Field(default=None, min_length=1, max_length=64)
    corrected_laboratory_method: Optional[str] = Field(default=None, min_length=1, max_length=128)

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_change(self):
        amended_values = (
            self.corrected_display_name,
            self.corrected_value,
            self.corrected_result_operator,
            self.corrected_unit,
            self.corrected_reference_low,
            self.corrected_reference_high,
            self.corrected_specimen,
            self.corrected_laboratory_method,
        )
        if self.action == "AMEND" and not any(value is not None for value in amended_values):
            raise ValueError("AMEND requires at least one corrected measurement field.")
        if self.action == "REMOVE" and any(value is not None for value in amended_values):
            raise ValueError("REMOVE cannot include corrected measurement fields.")
        if (
            self.corrected_reference_low is not None
            and self.corrected_reference_high is not None
            and self.corrected_reference_low > self.corrected_reference_high
        ):
            raise ValueError("Corrected reference_low cannot exceed corrected reference_high.")
        return self


class HumanReviewCorrectionPayload(BaseModel):
    schema_version: Literal["1.0"] = "1.0"
    status: Literal["PROPOSED_NOT_APPLIED"] = "PROPOSED_NOT_APPLIED"
    entity_corrections: List[EntityCorrection] = Field(default_factory=list, max_length=20)
    measurement_corrections: List[MeasurementCorrection] = Field(default_factory=list, max_length=20)

    model_config = ConfigDict(extra="forbid", strict=True)

    @model_validator(mode="after")
    def validate_payload(self):
        total = len(self.entity_corrections) + len(self.measurement_corrections)
        if total == 0:
            raise ValueError("At least one typed correction is required.")
        if total > 20:
            raise ValueError("At most 20 corrections are allowed per review.")
        statement_ids = [item.target_statement_id for item in self.entity_corrections]
        measurement_ids = [item.target_measurement_id for item in self.measurement_corrections]
        if len(statement_ids) != len(set(statement_ids)):
            raise ValueError("A statement may be corrected only once per review.")
        if len(measurement_ids) != len(set(measurement_ids)):
            raise ValueError("A measurement may be corrected only once per review.")
        if len(self.model_dump_json().encode("utf-8")) > 8192:
            raise ValueError("Correction payload exceeds the 8192-byte limit.")
        return self


class HumanReviewCreate(BaseModel):
    review_status: str = Field(..., pattern="^(CONFIRMED|REJECTED|MODIFIED|REQUIRES_FURTHER_WORKUP)$")
    reviewer_comments: Optional[str] = Field(default=None, max_length=2000)
    correction_payload: Optional[HumanReviewCorrectionPayload] = None

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("reviewer_comments")
    @classmethod
    def normalize_comments(cls, value: Optional[str]) -> Optional[str]:
        return value or None

    @model_validator(mode="after")
    def validate_decision_payload(self):
        if self.review_status == "MODIFIED":
            if not self.reviewer_comments:
                raise ValueError("MODIFIED reviews require a reviewer rationale.")
            if self.correction_payload is None:
                raise ValueError("MODIFIED reviews require a typed correction_payload.")
        elif self.correction_payload is not None:
            raise ValueError("correction_payload is allowed only for MODIFIED reviews.")
        return self


class HumanReviewResponse(BaseModel):
    id: int
    finding_id: int
    reviewer_id: Optional[int]
    review_status: str
    reviewer_comments: Optional[str]
    correction_payload: Optional[HumanReviewCorrectionPayload]
    original_output_preserved: bool
    reviewed_at: datetime
    decision: Optional["CorrectionDecisionResponse"] = None

    model_config = ConfigDict(from_attributes=True)


class CorrectionDecisionCreate(BaseModel):
    """An independent reviewer's decision on a proposed correction (four-eyes rule)."""

    decision: Literal["APPROVED", "REJECTED"]
    rationale: str = Field(..., min_length=3, max_length=2000)

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CorrectionDecisionResponse(BaseModel):
    id: int
    review_id: int
    decided_by_id: Optional[int]
    decision: str
    rationale: str
    decided_at: datetime

    model_config = ConfigDict(from_attributes=True)


HumanReviewResponse.model_rebuild()


class AuditEventResponse(BaseModel):
    id: int
    user_id: Optional[int]
    action: str
    resource_type: str
    resource_id: Optional[str]
    details: Optional[Dict[str, Any]]
    ip_address: Optional[str]
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------- System Telemetry ----------------
class SystemHealthResponse(BaseModel):
    status: str
    project: str
    version: str
    cuda_available: bool
    gpu_name: Optional[str]
    research_notice: str
    database_status: str
    # Database or uploads in a per-instance temp directory (serverless default); lost on restart.
    temporary_storage: bool = False
    active_cases: int
    total_findings: int
    health_scope: str
    models_status: Dict[str, str]
