"""Tenant-scoped Vendor management API endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.vendor import Vendor
from app.database.session import get_db_session
from app.modules.vendors.schemas import (
    VendorCreateRequest,
    VendorListResponse,
    VendorResponse,
    VendorStatus,
    VendorUpdateRequest,
)
from app.modules.vendors.service import VendorService, VendorServiceError

vendors_router = APIRouter(prefix="/vendors", tags=["Vendors"])


def _to_vendor_response(v: Vendor) -> VendorResponse:
    return VendorResponse(
        id=v.id,
        tenant_id=v.tenant_id,
        name=v.name,
        legal_name=v.legal_name,
        external_ref=v.external_ref,
        category=v.category,
        status=v.status,
        metadata_json=dict(v.metadata_json),
        created_at=v.created_at,
        updated_at=v.updated_at,
    )


@vendors_router.post(
    "",
    response_model=VendorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a tenant-owned vendor",
)
def create_vendor(
    payload: VendorCreateRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> VendorResponse:
    service = VendorService(session=session, context=context)
    try:
        vendor = service.create_vendor(
            name=payload.name,
            legal_name=payload.legal_name,
            external_ref=payload.external_ref,
            category=payload.category,
            status=payload.status,
            metadata_json=payload.metadata_json,
        )
    except VendorServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_vendor_response(vendor)


@vendors_router.get(
    "",
    response_model=VendorListResponse,
    status_code=status.HTTP_200_OK,
    summary="List tenant-owned vendors",
)
def list_vendors(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    vendor_status: Annotated[VendorStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VendorListResponse:
    service = VendorService(session=session, context=context)
    rows, total = service.list_vendors(
        status=vendor_status,
        search=search,
        limit=limit,
        offset=offset,
    )
    return VendorListResponse(total=total, vendors=[_to_vendor_response(v) for v in rows])


@vendors_router.get(
    "/{vendor_id}",
    response_model=VendorResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a tenant-owned vendor",
)
def get_vendor(
    vendor_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> VendorResponse:
    service = VendorService(session=session, context=context)
    try:
        vendor = service.get_vendor(vendor_id)
    except VendorServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_vendor_response(vendor)


@vendors_router.patch(
    "/{vendor_id}",
    response_model=VendorResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a tenant-owned vendor",
)
def update_vendor(
    vendor_id: UUID,
    payload: VendorUpdateRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> VendorResponse:
    service = VendorService(session=session, context=context)
    try:
        vendor = service.update_vendor(
            vendor_id,
            name=payload.name,
            legal_name=payload.legal_name,
            external_ref=payload.external_ref,
            category=payload.category,
            status=payload.status,
            metadata_json=payload.metadata_json,
        )
    except VendorServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_vendor_response(vendor)
