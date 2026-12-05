"""Spend Intelligence API endpoints for CSV import and spend record retrieval."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.models.spend import SpendImportBatch, SpendRecord
from app.database.session import get_db_session
from app.modules.spend_intelligence.schemas import (
    ImportRowError,
    PaymentStatus,
    SpendImportBatchResponse,
    SpendImportResponse,
    SpendRecordListResponse,
    SpendRecordResponse,
)
from app.modules.spend_intelligence.service import SpendService, SpendServiceError

spend_router = APIRouter(prefix="/spend", tags=["Spend Intelligence"])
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


def _to_batch_response(batch: SpendImportBatch) -> SpendImportBatchResponse:
    return SpendImportBatchResponse(
        id=batch.id,
        tenant_id=batch.tenant_id,
        source_filename=batch.source_filename,
        source_type=batch.source_type,
        total_rows=batch.total_rows,
        imported_rows=batch.imported_rows,
        duplicate_rows=batch.duplicate_rows,
        invalid_rows=batch.invalid_rows,
        status=batch.status,
        errors=[
            ImportRowError(row_number=int(e["row_number"]), error=str(e["error"]))
            for e in batch.errors_json
        ],
        created_at=batch.created_at,
    )


def _to_record_response(rec: SpendRecord) -> SpendRecordResponse:
    return SpendRecordResponse(
        id=rec.id,
        tenant_id=rec.tenant_id,
        vendor_id=rec.vendor_id,
        import_batch_id=rec.import_batch_id,
        row_number=rec.row_number,
        vendor_name_raw=rec.vendor_name_raw,
        invoice_number=rec.invoice_number,
        amount_minor=rec.amount_minor,
        currency=rec.currency,
        invoice_date=rec.invoice_date,
        due_date=rec.due_date,
        payment_status=rec.payment_status,
        source_system=rec.source_system,
        duplicate_fingerprint=rec.duplicate_fingerprint,
        is_potential_duplicate=rec.is_potential_duplicate,
        duplicate_of_record_id=rec.duplicate_of_record_id,
        created_at=rec.created_at,
    )


@spend_router.post(
    "/import",
    response_model=SpendImportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Import spend/invoice records from CSV",
)
async def import_spend_csv(
    file: Annotated[UploadFile, File(...)],
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> SpendImportResponse:
    max_bytes = settings.S5_MAX_UPLOAD_SIZE_MB * 1024 * 1024
    csv_bytes = await _read_bounded_csv(file, max_bytes)
    service = SpendService(session=session, context=context)
    try:
        batch, records = service.import_csv(
            filename=file.filename or "spend.csv",
            csv_bytes=csv_bytes,
        )
    except SpendServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return SpendImportResponse(
        batch=_to_batch_response(batch),
        records=[_to_record_response(r) for r in records],
    )


@spend_router.get(
    "/records",
    response_model=SpendRecordListResponse,
    status_code=status.HTTP_200_OK,
    summary="List imported spend records",
)
def list_spend_records(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    vendor_id: Annotated[UUID | None, Query()] = None,
    payment_status: Annotated[PaymentStatus | None, Query()] = None,
    is_potential_duplicate: Annotated[bool | None, Query()] = None,
    batch_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SpendRecordListResponse:
    service = SpendService(session=session, context=context)
    rows, total = service.list_records(
        vendor_id=vendor_id,
        payment_status=payment_status,
        is_potential_duplicate=is_potential_duplicate,
        batch_id=batch_id,
        limit=limit,
        offset=offset,
    )
    return SpendRecordListResponse(total=total, records=[_to_record_response(r) for r in rows])


@spend_router.get(
    "/batches/{batch_id}",
    response_model=SpendImportBatchResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve spend import batch details",
)
def get_spend_batch(
    batch_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> SpendImportBatchResponse:
    service = SpendService(session=session, context=context)
    try:
        batch = service.get_batch(batch_id)
    except SpendServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _to_batch_response(batch)
