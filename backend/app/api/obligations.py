"""Contract Intelligence API endpoints for obligation extraction and human validation."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.session import get_db_session
from app.modules.contract_intelligence.llm import (
    LLMProvider,
    MockLLMProvider,
    OpenAICompatibleLLMProvider,
    UnconfiguredLLMProvider,
)
from app.modules.contract_intelligence.schemas import (
    ContractObligationResponse,
    ExtractionRunSummary,
    ObligationEvidenceResponse,
    ObligationExtractionResponse,
    ObligationListResponse,
    ObligationType,
    ObligationValidationRequest,
    ValidationStatus,
)
from app.modules.contract_intelligence.service import (
    ContractIntelligenceError,
    ContractIntelligenceService,
)

obligations_router = APIRouter(tags=["Contract Obligations"])


def _get_app_settings(request: Request) -> Settings:
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


def get_llm_provider(
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> LLMProvider:
    """Resolve the configured LLMProvider implementation."""
    if settings.S5_LLM_PROVIDER == "openai_compatible" and settings.S5_LLM_API_KEY:
        return OpenAICompatibleLLMProvider(
            api_key=settings.S5_LLM_API_KEY,
            model_name=settings.S5_LLM_MODEL,
            base_url=settings.S5_LLM_BASE_URL,
            timeout_seconds=settings.S5_LLM_TIMEOUT_SECONDS,
            max_response_bytes=settings.S5_LLM_MAX_RESPONSE_BYTES,
        )
    if settings.S5_LLM_PROVIDER == "mock":
        return MockLLMProvider(model_name=settings.S5_LLM_MODEL)
    return UnconfiguredLLMProvider(model_name=settings.S5_LLM_MODEL)


def _build_service(
    *,
    session: Session,
    context: AuthenticatedContext,
    llm_provider: LLMProvider,
    settings: Settings,
) -> ContractIntelligenceService:
    return ContractIntelligenceService(
        session=session,
        context=context,
        llm_provider=llm_provider,
        min_confidence=settings.S5_OBLIGATION_MIN_CONFIDENCE,
        lease_seconds=settings.S5_OBLIGATION_LEASE_SECONDS,
    )


def _to_run_summary(run: ObligationExtractionRun) -> ExtractionRunSummary:
    return ExtractionRunSummary(
        id=run.id,
        document_id=run.document_id,
        status=run.status,
        provider_name=run.provider_name,
        model_name=run.model_name,
        input_page_count=run.input_page_count,
        obligations_count=run.obligations_count,
        unresolved_fields=list(run.unresolved_fields),
        warnings=list(run.warnings),
        error_code=run.error_code,
        error_message=run.error_message,
        started_at=run.started_at,
        completed_at=run.completed_at,
    )


def _to_obligation_response(ob: ContractObligation) -> ContractObligationResponse:
    effective_value = ob.corrected_value if ob.corrected_value is not None else ob.extracted_value
    return ContractObligationResponse(
        id=ob.id,
        tenant_id=ob.tenant_id,
        document_id=ob.document_id,
        document_page_id=ob.document_page_id,
        extraction_run_id=ob.extraction_run_id,
        obligation_type=ob.obligation_type,
        extracted_value=ob.extracted_value,
        corrected_value=ob.corrected_value,
        effective_value=effective_value,
        normalized_value=ob.normalized_value,
        source_attribution=ob.source_attribution,
        page_number=ob.page_number,
        evidence_text=ob.evidence_text,
        source_extraction_method=ob.source_extraction_method,
        confidence_score=ob.confidence_score,
        validation_status=ob.validation_status,
        is_active=ob.is_active,
        version=ob.version,
        review_notes=ob.review_notes,
        validated_by_user_id=ob.validated_by_user_id,
        validated_at=ob.validated_at,
        extracted_at=ob.extracted_at,
        warnings=list(ob.warnings),
    )


@obligations_router.post(
    "/documents/{document_id}/obligations/extract",
    response_model=ObligationExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract structured contractual obligations from an extracted document",
)
def extract_document_obligations(
    document_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    force: Annotated[bool, Query()] = False,
) -> ObligationExtractionResponse:
    """Trigger structured obligation extraction for an eligible tenant-owned document."""
    service = _build_service(
        session=session,
        context=context,
        llm_provider=llm_provider,
        settings=settings,
    )
    try:
        run, obligations, reused = service.extract_obligations(document_id, force=force)
    except ContractIntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ObligationExtractionResponse(
        document_id=document_id,
        reused_existing=reused,
        run=_to_run_summary(run),
        obligations=[_to_obligation_response(ob) for ob in obligations],
    )


@obligations_router.get(
    "/documents/{document_id}/obligations",
    response_model=ObligationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List extracted contractual obligations for a document",
)
def list_document_obligations(
    document_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    validation_status: Annotated[ValidationStatus | None, Query()] = None,
    obligation_type: Annotated[ObligationType | None, Query()] = None,
    include_inactive: Annotated[bool, Query()] = False,
) -> ObligationListResponse:
    """List extracted obligations for a tenant-owned document."""
    service = _build_service(
        session=session,
        context=context,
        llm_provider=llm_provider,
        settings=settings,
    )
    try:
        obligations = service.list_document_obligations(
            document_id,
            validation_status=validation_status,
            obligation_type=obligation_type,
            include_inactive=include_inactive,
        )
    except ContractIntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ObligationListResponse(
        document_id=document_id,
        total=len(obligations),
        obligations=[_to_obligation_response(ob) for ob in obligations],
    )


@obligations_router.get(
    "/obligations/{obligation_id}",
    response_model=ContractObligationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single extracted obligation",
)
def get_obligation(
    obligation_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> ContractObligationResponse:
    """Retrieve a single tenant-owned obligation."""
    service = _build_service(
        session=session,
        context=context,
        llm_provider=llm_provider,
        settings=settings,
    )
    try:
        obligation = service.get_obligation(obligation_id)
    except ContractIntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_obligation_response(obligation)


@obligations_router.get(
    "/obligations/{obligation_id}/evidence",
    response_model=ObligationEvidenceResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve source page evidence for an extracted obligation",
)
def get_obligation_evidence(
    obligation_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> ObligationEvidenceResponse:
    """Retrieve source page provenance and evidence text for an obligation."""
    service = _build_service(
        session=session,
        context=context,
        llm_provider=llm_provider,
        settings=settings,
    )
    try:
        obligation, page = service.get_obligation_evidence(obligation_id)
    except ContractIntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ObligationEvidenceResponse(
        obligation_id=obligation.id,
        document_id=obligation.document_id,
        document_page_id=page.id,
        page_number=obligation.page_number,
        source_extraction_method=obligation.source_extraction_method,
        source_attribution=obligation.source_attribution,
        evidence_text=obligation.evidence_text,
        page_quality_status=page.quality_status,
        page_confidence_score=page.confidence_score,
        obligation_confidence_score=obligation.confidence_score,
        extracted_at=obligation.extracted_at,
        warnings=list(obligation.warnings),
    )


@obligations_router.patch(
    "/obligations/{obligation_id}/validation",
    response_model=ContractObligationResponse,
    status_code=status.HTTP_200_OK,
    summary="Validate, reject, or correct an extracted obligation",
)
def validate_obligation(
    obligation_id: UUID,
    payload: ObligationValidationRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> ContractObligationResponse:
    """Apply authorized human validation or correction to an extracted obligation."""
    service = _build_service(
        session=session,
        context=context,
        llm_provider=llm_provider,
        settings=settings,
    )
    try:
        obligation = service.validate_obligation(
            obligation_id,
            validation_status=payload.validation_status,
            corrected_value=payload.corrected_value,
            review_notes=payload.review_notes,
            expected_version=payload.expected_version,
        )
    except ContractIntelligenceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_obligation_response(obligation)
