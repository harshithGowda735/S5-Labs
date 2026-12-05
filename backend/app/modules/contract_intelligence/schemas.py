"""Pydantic v2 schemas for Contract Intelligence obligation extraction and validation."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

ObligationType = Literal[
    "PAYMENT_OBLIGATION",
    "CONTRACT_VALUE",
    "CONTRACT_START_DATE",
    "CONTRACT_END_DATE",
    "RENEWAL_DATE",
    "RENEWAL_CONDITION",
    "RENEWAL_NOTICE_PERIOD",
    "MIN_SEAT_COMMITMENT",
    "PURCHASED_SEAT_QUANTITY",
    "PAYMENT_FREQUENCY",
    "PAYMENT_TERMS",
    "SLA_COMMITMENT",
    "TERMINATION_CONDITION",
    "OTHER",
]

SourceAttribution = Literal["EXPLICIT", "INFERRED", "UNRESOLVED"]
ValidationStatus = Literal["PENDING_REVIEW", "VALIDATED", "REJECTED", "NEEDS_CORRECTION"]
HumanValidationDecision = Literal["VALIDATED", "REJECTED", "NEEDS_CORRECTION"]


class ExtractedObligationCandidate(BaseModel):
    """Structured obligation candidate emitted by an LLMProvider before grounding checks."""

    obligation_type: ObligationType
    extracted_value: str | None = None
    normalized_value: dict[str, Any] | None = None
    source_attribution: SourceAttribution = "EXPLICIT"
    page_number: int = Field(ge=1)
    evidence_text: str = Field(min_length=1)
    confidence_score: float | None = Field(default=None, ge=0.0, le=1.0)
    notes: str | None = None


class ContractObligationExtractionOutput(BaseModel):
    """Top-level structured output expected from LLMProvider.extract_structured."""

    obligations: list[ExtractedObligationCandidate] = Field(default_factory=list)
    unresolved_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ExtractionRunSummary(BaseModel):
    """Metadata summary for an obligation extraction run."""

    id: UUID
    document_id: UUID
    status: str
    provider_name: str
    model_name: str
    input_page_count: int
    obligations_count: int
    unresolved_fields: list[str]
    warnings: list[str]
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class ContractObligationResponse(BaseModel):
    """API representation of a persisted, evidence-backed contractual obligation."""

    id: UUID
    tenant_id: UUID
    document_id: UUID
    document_page_id: UUID
    extraction_run_id: UUID
    obligation_type: str
    extracted_value: str | None
    corrected_value: str | None
    effective_value: str | None
    normalized_value: dict[str, Any] | None
    source_attribution: str
    page_number: int
    evidence_text: str
    source_extraction_method: str
    confidence_score: float | None
    validation_status: str
    is_active: bool
    version: int
    review_notes: str | None
    validated_by_user_id: UUID | None
    validated_at: datetime | None
    extracted_at: datetime
    warnings: list[str]


class ObligationExtractionResponse(BaseModel):
    """Response for triggering obligation extraction on a document."""

    document_id: UUID
    reused_existing: bool
    run: ExtractionRunSummary
    obligations: list[ContractObligationResponse]


class ObligationListResponse(BaseModel):
    """Response listing extracted obligations for a document."""

    document_id: UUID
    total: int
    obligations: list[ContractObligationResponse]


class ObligationEvidenceResponse(BaseModel):
    """Detailed source provenance and page evidence for an extracted obligation."""

    obligation_id: UUID
    document_id: UUID
    document_page_id: UUID
    page_number: int
    source_extraction_method: str
    source_attribution: str
    evidence_text: str
    page_quality_status: str
    page_confidence_score: float | None
    obligation_confidence_score: float | None
    extracted_at: datetime
    warnings: list[str]


class ObligationValidationRequest(BaseModel):
    """Human review/correction payload for an extracted obligation."""

    validation_status: HumanValidationDecision
    corrected_value: str | None = Field(default=None, max_length=4000)
    review_notes: str | None = Field(default=None, max_length=2000)
    expected_version: int | None = Field(default=None, ge=1)
