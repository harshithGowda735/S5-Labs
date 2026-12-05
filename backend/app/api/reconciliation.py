"""Deterministic Spend, Usage, and Contract Reconciliation API endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.session import get_db_session
from app.modules.reconciliation.schemas import (
    TenantReconciliationSummaryResponse,
    VendorReconciliationReport,
)
from app.modules.reconciliation.service import (
    ReconciliationService,
    ReconciliationServiceError,
)

reconciliation_router = APIRouter(prefix="/reconciliation", tags=["Reconciliation"])


@reconciliation_router.get(
    "/vendors/{vendor_id}",
    response_model=VendorReconciliationReport,
    status_code=status.HTTP_200_OK,
    summary="Reconcile spend and usage against validated contract obligations for a vendor",
)
def reconcile_vendor(
    vendor_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> VendorReconciliationReport:
    service = ReconciliationService(session=session, context=context)
    try:
        return service.reconcile_vendor(vendor_id)
    except ReconciliationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@reconciliation_router.get(
    "/summary",
    response_model=TenantReconciliationSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Tenant-wide deterministic spend, usage, and contract reconciliation summary",
)
def reconcile_summary(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> TenantReconciliationSummaryResponse:
    service = ReconciliationService(session=session, context=context)
    return service.reconcile_all_vendors()
