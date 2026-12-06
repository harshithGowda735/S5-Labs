"""Document ingestion API endpoints."""

from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.core.config import Settings, get_settings
from app.database.models.document import Document, ExtractionJob
from app.database.session import get_db_session
from app.modules.ingestion.ocr import OCREngine, RapidOCREngine
from app.modules.ingestion.pdf_processor import PDFProcessor
from app.modules.ingestion.quality import QualityThresholds, TextQualityAssessor
from app.modules.ingestion.schemas import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentPageResponse,
    DocumentPagesResponse,
    DocumentUploadResponse,
    ExtractionJobSummary,
    ExtractionStatusResponse,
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


def get_ocr_engine(
    request: Request,
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> OCREngine | None:
    """Resolve the application-lifecycle OCREngine when OCR is enabled."""
    if not settings.S5_OCR_ENABLED:
        return None
    state_engine: OCREngine | None = getattr(request.app.state, "ocr_engine", None)
    if state_engine is not None:
        return state_engine
    engine = RapidOCREngine()
    request.app.state.ocr_engine = engine
    return engine


def _build_service(
    *,
    session: Session,
    storage: DocumentStorage,
    context: AuthenticatedContext,
    settings: Settings,
    ocr_engine: OCREngine | None = None,
) -> IngestionService:
    assessor = TextQualityAssessor(
        thresholds=QualityThresholds(
            min_meaningful_chars=settings.S5_PDF_MIN_MEANINGFUL_CHARS,
            max_garbled_ratio=settings.S5_PDF_MAX_GARBLED_RATIO,
            image_coverage_threshold=settings.S5_PDF_IMAGE_COVERAGE_THRESHOLD,
        )
    )
    processor = PDFProcessor(
        quality_assessor=assessor,
        max_pages=settings.S5_MAX_PDF_PAGES,
        max_page_text_chars=settings.S5_MAX_PAGE_TEXT_CHARS,
    )
    return IngestionService(
        session=session,
        storage=storage,
        context=context,
        max_upload_size_mb=settings.S5_MAX_UPLOAD_SIZE_MB,
        storage_backend=settings.S5_DOCUMENT_STORAGE_BACKEND,
        pdf_processor=processor,
        quality_assessor=assessor,
        ocr_engine=ocr_engine,
        ocr_enabled=settings.S5_OCR_ENABLED,
        ocr_render_dpi=settings.S5_OCR_RENDER_DPI,
        ocr_timeout_seconds=settings.S5_OCR_TIMEOUT_SECONDS,
        ocr_min_confidence=settings.S5_OCR_MIN_CONFIDENCE,
        extraction_lease_seconds=settings.S5_EXTRACTION_LEASE_SECONDS,
    )


def _to_job_summary(job: ExtractionJob) -> ExtractionJobSummary:
    return ExtractionJobSummary(
        id=job.id,
        status=job.status,
        ocr_pages_count=job.ocr_pages_count,
        failed_pages_count=job.failed_pages_count,
        error_code=job.error_code,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


def _to_detail_response(
    document: Document, latest_job: ExtractionJob | None
) -> DocumentDetailResponse:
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
        latest_job=_to_job_summary(latest_job) if latest_job is not None else None,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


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
    service = _build_service(session=session, storage=storage, context=context, settings=settings)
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
        job=_to_job_summary(job),
        created_at=document.created_at,
    )


@documents_router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_documents(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentListResponse:
    """List tenant-scoped uploaded contract documents."""
    rows = list(
        session.execute(
            select(Document)
            .where(Document.tenant_id == context.tenant_id)
            .order_by(Document.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    total = session.execute(
        select(func.count()).select_from(Document).where(Document.tenant_id == context.tenant_id)
    ).scalar_one()
    return DocumentListResponse(
        items=[_to_detail_response(doc, None) for doc in rows],
        total=int(total),
        limit=limit,
        offset=offset,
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
    service = _build_service(session=session, storage=storage, context=context, settings=settings)
    try:
        document, latest_job = service.get_document(document_id)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return _to_detail_response(document, latest_job)


@documents_router.post(
    "/{document_id}/extract",
    response_model=DocumentDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def extract_document(
    document_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    storage: Annotated[DocumentStorage, Depends(get_document_storage)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    ocr_engine: Annotated[OCREngine | None, Depends(get_ocr_engine)],
    reprocess_ocr: bool = False,
) -> DocumentDetailResponse:
    """Validate PDF structure, extract text, and run conditional OCR on eligible pages."""
    service = _build_service(
        session=session,
        storage=storage,
        context=context,
        settings=settings,
        ocr_engine=ocr_engine,
    )
    try:
        document, job, _ = service.extract_document_text(document_id, reprocess_ocr=reprocess_ocr)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return _to_detail_response(document, job)


@documents_router.get(
    "/{document_id}/pages",
    response_model=DocumentPagesResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document_pages(
    document_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    storage: Annotated[DocumentStorage, Depends(get_document_storage)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> DocumentPagesResponse:
    """Retrieve 1-based page-level extraction results and quality assessments."""
    service = _build_service(session=session, storage=storage, context=context, settings=settings)
    try:
        document, pages = service.get_document_pages(document_id)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return DocumentPagesResponse(
        document_id=document.id,
        extraction_status=document.extraction_status,
        page_count=document.page_count,
        pages=[
            DocumentPageResponse(
                id=p.id,
                document_id=p.document_id,
                page_number=p.page_number,
                extraction_method=p.extraction_method,
                embedded_text=p.embedded_text,
                ocr_text=p.ocr_text,
                extracted_text=p.extracted_text,
                character_count=p.character_count,
                extraction_status=p.extraction_status,
                quality_status=p.quality_status,
                ocr_required=p.ocr_required,
                confidence_score=p.confidence_score,
                ocr_metadata=p.ocr_metadata,
                warnings=list(p.warnings),
                processed_at=p.processed_at,
            )
            for p in pages
        ],
    )


@documents_router.get(
    "/{document_id}/extraction-status",
    response_model=ExtractionStatusResponse,
    status_code=status.HTTP_200_OK,
)
async def get_extraction_status(
    document_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    storage: Annotated[DocumentStorage, Depends(get_document_storage)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> ExtractionStatusResponse:
    """Retrieve the current extraction status and latest job summary for a document."""
    service = _build_service(session=session, storage=storage, context=context, settings=settings)
    try:
        document, latest_job = service.get_document(document_id)
    except IngestionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return ExtractionStatusResponse(
        document_id=document.id,
        extraction_status=document.extraction_status,
        page_count=document.page_count,
        latest_job=_to_job_summary(latest_job) if latest_job is not None else None,
    )
