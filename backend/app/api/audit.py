"""Tamper-Evident Audit Ledger & Evidence Graph API endpoints (Phase 9)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.executions import get_adapter_registry
from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.audit import AuditEvent
from app.database.session import get_db_session
from app.modules.audit.schemas import (
    AuditChainVerifyResponse,
    AuditEventListResponse,
    AuditEventResponse,
    EvidenceLineageResponse,
)
from app.modules.audit.service import AuditLedgerService
from app.modules.execution_gateway.adapters import AdapterRegistry
from app.modules.verification.service import VerificationService, VerificationServiceError

audit_router = APIRouter(prefix="/audit", tags=["Audit & Verification"])


def _to_audit_response(ev: AuditEvent) -> AuditEventResponse:
    return AuditEventResponse(
        id=ev.id,
        tenant_id=ev.tenant_id,
        seq_num=ev.seq_num,
        actor_id=ev.actor_id,
        event_type=ev.event_type,
        entity_type=ev.entity_type,
        entity_id=ev.entity_id,
        payload_json=ev.payload_json,
        payload_hash=ev.payload_hash,
        prev_hash=ev.prev_hash,
        event_hash=ev.event_hash,
        occurred_at=ev.occurred_at,
        created_at=ev.created_at,
    )


@audit_router.get(
    "/events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
    summary="List tenant-scoped, hash-chained audit events",
)
def list_audit_events(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    entity_type: Annotated[str | None, Query(max_length=64)] = None,
    entity_id: Annotated[str | None, Query(max_length=128)] = None,
    event_type: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditEventListResponse:
    service = AuditLedgerService(session=session, context=context)
    items, total = service.list_events(
        entity_type=entity_type,
        entity_id=entity_id,
        event_type=event_type,
        limit=limit,
        offset=offset,
    )
    return AuditEventListResponse(
        items=[_to_audit_response(ev) for ev in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@audit_router.post(
    "/verify-chain",
    response_model=AuditChainVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify SHA-256 hash-chain integrity for the authenticated tenant",
)
def verify_audit_chain(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> AuditChainVerifyResponse:
    service = AuditLedgerService(session=session, context=context)
    result = service.verify_chain()
    return AuditChainVerifyResponse(
        valid=result.valid,
        checked_events=result.checked_events,
        head_seq_num=result.head_seq_num,
        head_event_hash=result.head_event_hash,
        failure_reason=result.failure_reason,
        failed_seq_num=result.failed_seq_num,
    )


@audit_router.get(
    "/evidence/{execution_id}",
    response_model=EvidenceLineageResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve full lifecycle traceability (Obligation -> Verification -> Audit)",
)
def get_execution_evidence_lineage(
    execution_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    adapter_registry: Annotated[AdapterRegistry, Depends(get_adapter_registry)],
) -> EvidenceLineageResponse:
    verif_service = VerificationService(
        session=session,
        context=context,
        adapter_registry=adapter_registry,
    )
    try:
        lineage = verif_service.get_execution_lineage(execution_id)
    except VerificationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return EvidenceLineageResponse(
        execution=lineage["execution"],
        verification_records=lineage["verification_records"],
        authorization_token=lineage["authorization_token"],
        approval=lineage["approval"],
        decision=lineage["decision"],
        policies=lineage["policies"],
        obligations=lineage["obligations"],
        documents=lineage["documents"],
        audit_events=[_to_audit_response(ev) for ev in lineage["audit_events"]],
    )
