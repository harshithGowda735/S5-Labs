"""Usage Reconciliation API endpoints for CSV usage snapshot import and history."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.models.usage import UsageImportBatch, UsageSnapshot
from app.database.session import get_db_session
from app.modules.usage_reconciliation.schemas import (
    UsageImportBatchResponse,
    UsageImportResponse,
    UsageImportRowError,
    UsageSnapshotListResponse,
    UsageSnapshotResponse,
)
from app.modules.usage_reconciliation.service import UsageService, UsageServiceError

usage_router = APIRouter(prefix="/usage", tags=["Usage Reconciliation"])
_CSV_CHUNK_SIZE = 64 * 1024


def _get_app_settings(request: Request) -> Settings:
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


async def _read_bounded_csv(file: UploadFile, max_bytes: int) -> bytes:
    buffer = bytearray()
    while True:
        chunk = await file.read(_CSV_CHUNK_SIZE)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Uploaded CSV exceeds maximum allowed size",
            )
    return bytes(buffer)


def _to_batch_response(batch: UsageImportBatch) -> UsageImportBatchResponse:
    return UsageImportBatchResponse(
        id=batch.id,
        tenant_id=batch.tenant_id,
        source_filename=batch.source_filename,
        total_rows=batch.total_rows,
        imported_rows=batch.imported_rows,
        invalid_rows=batch.invalid_rows,
        status=batch.status,
        errors=[
            UsageImportRowError(row_number=int(e["row_number"]), error=str(e["error"]))
            for e in batch.errors_json
        ],
        created_at=batch.created_at,
    )


def _to_snapshot_response(snap: UsageSnapshot) -> UsageSnapshotResponse:
    return UsageSnapshotResponse(
        id=snap.id,
        tenant_id=snap.tenant_id,
        vendor_id=snap.vendor_id,
        import_batch_id=snap.import_batch_id,
        row_number=snap.row_number,
        product_name=snap.product_name,
        purchased_seats=snap.purchased_seats,
        assigned_seats=snap.assigned_seats,
        active_users=snap.active_users,
        dormant_users=snap.dormant_users,
        snapshot_date=snap.snapshot_date,
        created_at=snap.created_at,
    )


@usage_router.post(
    "/import",
    response_model=UsageImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import SaaS usage snapshots from CSV",
)
async def import_usage_csv(
    file: Annotated[UploadFile, File(...)],
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> UsageImportResponse:
    max_bytes = settings.S5_MAX_UPLOAD_SIZE_MB * 1024 * 1024
    csv_bytes = await _read_bounded_csv(file, max_bytes)
    service = UsageService(session=session, context=context)
    try:
        batch, snapshots = service.import_csv(
            filename=file.filename or "usage.csv",
            csv_bytes=csv_bytes,
        )
    except UsageServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return UsageImportResponse(
        batch=_to_batch_response(batch),
        snapshots=[_to_snapshot_response(s) for s in snapshots],
    )


@usage_router.get(
    "/snapshots",
    response_model=UsageSnapshotListResponse,
    status_code=status.HTTP_200_OK,
    summary="List historical usage snapshots",
)
def list_usage_snapshots(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    vendor_id: Annotated[UUID | None, Query()] = None,
    product_name: Annotated[str | None, Query(max_length=100)] = None,
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UsageSnapshotListResponse:
    service = UsageService(session=session, context=context)
    rows, total = service.list_snapshots(
        vendor_id=vendor_id,
        product_name=product_name,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )
    return UsageSnapshotListResponse(
        total=total, snapshots=[_to_snapshot_response(s) for s in rows]
    )


@usage_router.get(
    "/batches/{batch_id}",
    response_model=UsageImportBatchResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve usage import batch details",
)
def get_usage_batch(
    batch_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> UsageImportBatchResponse:
    service = UsageService(session=session, context=context)
    try:
        batch = service.get_batch(batch_id)
    except UsageServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_batch_response(batch)
