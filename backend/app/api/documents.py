"""Document ingestion API endpoints."""

from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.session import get_db_session
from app.modules.ingestion.schemas import (
    DocumentDetailResponse,
    DocumentUploadResponse,
    ExtractionJobSummary,
)
from app.modules.ingestion.service import IngestionError, IngestionService
from app.modules.ingestion.storage import DocumentStorage, LocalDocumentStorage

documents_router = APIRouter(prefix="/documents", tags=["Documents"])
_UPLOAD_CHUNK_SIZE_BYTES = 64 * 1024


async def _read_bounded_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Read an UploadFile in bounded chunks, aborting immediately if max_bytes is exceeded."""
    buffer = bytearray()
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_SIZE_BYTES)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded file exceeds maximum allowed size of {max_mb} MB",
            )
    return bytes(buffer)


def _get_app_settings(request: Request) -> Settings:
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


def get_document_storage(
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> DocumentStorage:
    """Resolve the configured DocumentStorage implementation."""
    return LocalDocumentStorage(root_dir=Path(settings.S5_DOCUMENT_STORAGE_PATH))


@documents_router.post(
    "",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    storage: Annotated[DocumentStorage, Depends(get_document_storage)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    file: Annotated[UploadFile, File(...)],
    vendor_id: Annotated[UUID | None, Form()] = None,
) -> DocumentUploadResponse:
    """Upload, validate, deduplicate, and store a vendor contract PDF."""
    max_bytes = settings.S5_MAX_UPLOAD_SIZE_MB * 1024 * 1024
    data = await _read_bounded_upload(file, max_bytes=max_bytes)
    service = IngestionService(
        session=session,
        storage=storage,
        context=context,
        max_upload_size_mb=settings.S5_MAX_UPLOAD_SIZE_MB,
        storage_backend=settings.S5_DOCUMENT_STORAGE_BACKEND,
    )
    try:
        document, job = service.upload_pdf(
            filename=file.filename,
            content_type=file.content_type,
            data=data,
            vendor_id=vendor_id,
        )
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return DocumentUploadResponse(
        document_id=document.id,
        tenant_id=document.tenant_id,
        vendor_id=document.vendor_id,
        original_filename=document.original_filename,
        content_type=document.content_type,
        file_size_bytes=document.file_size_bytes,
        sha256_hash=document.sha256_hash,
        extraction_status=document.extraction_status,
        job=ExtractionJobSummary(
            id=job.id,
            status=job.status,
            ocr_pages_count=job.ocr_pages_count,
            failed_pages_count=job.failed_pages_count,
            error_code=job.error_code,
            created_at=job.created_at,
        ),
        created_at=document.created_at,
    )


@documents_router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document(
    document_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    storage: Annotated[DocumentStorage, Depends(get_document_storage)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> DocumentDetailResponse:
    """Fetch document metadata and latest extraction job status for the current tenant."""
    service = IngestionService(
        session=session,
        storage=storage,
        context=context,
        max_upload_size_mb=settings.S5_MAX_UPLOAD_SIZE_MB,
        storage_backend=settings.S5_DOCUMENT_STORAGE_BACKEND,
    )
    try:
        document, latest_job = service.get_document(document_id)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return DocumentDetailResponse(
        document_id=document.id,
        tenant_id=document.tenant_id,
        vendor_id=document.vendor_id,
        original_filename=document.original_filename,
        content_type=document.content_type,
        file_size_bytes=document.file_size_bytes,
        sha256_hash=document.sha256_hash,
        storage_backend=document.storage_backend,
        extraction_status=document.extraction_status,
        page_count=document.page_count,
        latest_job=(
            ExtractionJobSummary(
                id=latest_job.id,
                status=latest_job.status,
                ocr_pages_count=latest_job.ocr_pages_count,
                failed_pages_count=latest_job.failed_pages_count,
                error_code=latest_job.error_code,
                created_at=latest_job.created_at,
            )
            if latest_job is not None
            else None
        ),
        created_at=document.created_at,
        updated_at=document.updated_at,
    )
