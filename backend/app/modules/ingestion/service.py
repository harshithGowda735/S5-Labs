"""Document ingestion service: validation, SHA-256 deduplication, and persistence."""

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime
from pathlib import PurePosixPath, PureWindowsPath
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.document import Document, DocumentPage, ExtractionJob
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository
from app.modules.ingestion.pdf_processor import PDFProcessingError, PDFProcessor
from app.modules.ingestion.storage import DocumentStorage

ALLOWED_PDF_MIME_TYPES = frozenset({"application/pdf", "application/x-pdf"})
PDF_MAGIC_BYTES = b"%PDF-"
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
logger = logging.getLogger("s5.ingestion")


class IngestionError(Exception):
    """Base error for document ingestion failures."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class DocumentValidationError(IngestionError):
    """Raised when an uploaded file fails size, MIME, or magic-byte checks."""


class DuplicateDocumentError(IngestionError):
    """Raised when a tenant uploads a document with an existing SHA-256 digest."""

    def __init__(self, existing_document_id: UUID) -> None:
        super().__init__(
            f"Duplicate document already exists for this tenant (id={existing_document_id})",
            status_code=409,
        )
        self.existing_document_id = existing_document_id


class DocumentNotFoundError(IngestionError):
    """Raised when a document does not exist within the authenticated tenant."""

    def __init__(self, document_id: UUID) -> None:
        super().__init__(f"Document '{document_id}' not found", status_code=404)


def sanitize_filename(raw_filename: str | None) -> str:
    """Strip directory components and unsafe characters for display metadata only."""
    if not raw_filename:
        return "document.pdf"
    base = PureWindowsPath(PurePosixPath(raw_filename).name).name
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        return "document.pdf"
    return cleaned[:255]


class IngestionService:
    """Handles PDF validation, SHA-256 deduplication, storage, and DB metadata."""

    def __init__(
        self,
        *,
        session: Session,
        storage: DocumentStorage,
        context: AuthenticatedContext,
        max_upload_size_mb: int,
        storage_backend: str = "local",
        pdf_processor: PDFProcessor | None = None,
    ) -> None:
        self._session = session
        self._storage = storage
        self._context = context
        self._max_upload_bytes = max_upload_size_mb * 1024 * 1024
        self._storage_backend = storage_backend
        self._pdf_processor = pdf_processor or PDFProcessor()
        self._doc_repo = TenantScopedRepository(session=session, model=Document, context=context)
        self._job_repo = TenantScopedRepository(
            session=session, model=ExtractionJob, context=context
        )
        self._page_repo = TenantScopedRepository(
            session=session, model=DocumentPage, context=context
        )
        self._vendor_repo = TenantScopedRepository(session=session, model=Vendor, context=context)

    def upload_pdf(
        self,
        *,
        filename: str | None,
        content_type: str | None,
        data: bytes,
        vendor_id: UUID | None = None,
    ) -> tuple[Document, ExtractionJob]:
        """Validate, deduplicate, store, and register a PDF document."""
        if not data:
            raise DocumentValidationError("Uploaded file is empty", status_code=422)

        if len(data) > self._max_upload_bytes:
            raise DocumentValidationError(
                f"Uploaded file exceeds maximum allowed size of "
                f"{self._max_upload_bytes // (1024 * 1024)} MB",
                status_code=413,
            )

        normalized_mime = (content_type or "").split(";", maxsplit=1)[0].strip().lower()
        if normalized_mime not in ALLOWED_PDF_MIME_TYPES:
            raise DocumentValidationError(
                f"Unsupported content type '{content_type or 'unknown'}'; expected application/pdf",
                status_code=415,
            )

        if not data.startswith(PDF_MAGIC_BYTES):
            raise DocumentValidationError(
                "Invalid PDF content: missing '%PDF-' file signature",
                status_code=422,
            )

        if vendor_id is not None and self._vendor_repo.get_by_id(vendor_id) is None:
            raise DocumentValidationError(
                f"Vendor '{vendor_id}' not found for authenticated tenant",
                status_code=404,
            )

        sha256_hash = hashlib.sha256(data).hexdigest()
        existing_id = self._session.execute(
            select(Document.id).where(
                Document.tenant_id == self._context.tenant_id,
                Document.sha256_hash == sha256_hash,
            )
        ).scalar_one_or_none()
        if existing_id is not None:
            raise DuplicateDocumentError(existing_id)

        document_id = uuid.uuid4()
        storage_key = f"{self._context.tenant_id}/{document_id}.pdf"
        self._storage.save(storage_key, data)

        try:
            document = Document(
                id=document_id,
                tenant_id=self._context.tenant_id,
                vendor_id=vendor_id,
                uploaded_by_user_id=self._context.user_id,
                original_filename=sanitize_filename(filename),
                content_type=normalized_mime,
                file_size_bytes=len(data),
                sha256_hash=sha256_hash,
                storage_backend=self._storage_backend,
                storage_key=storage_key,
                extraction_status="PENDING",
            )
            self._doc_repo.add(document)

            job = ExtractionJob(
                tenant_id=self._context.tenant_id,
                document_id=document.id,
                status="PENDING",
            )
            self._job_repo.add(job)
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._safe_delete_storage(storage_key)
            concurrent_id = self._session.execute(
                select(Document.id).where(
                    Document.tenant_id == self._context.tenant_id,
                    Document.sha256_hash == sha256_hash,
                )
            ).scalar_one_or_none()
            if concurrent_id is not None:
                raise DuplicateDocumentError(concurrent_id) from exc
            raise
        except Exception:
            self._session.rollback()
            self._safe_delete_storage(storage_key)
            raise

        return document, job

    def _safe_delete_storage(self, storage_key: str) -> None:
        """Attempt best-effort cleanup without masking the original exception."""
        try:
            self._storage.delete(storage_key)
        except Exception as cleanup_exc:
            logger.warning(
                "Failed to delete orphaned document during rollback",
                extra={"extra_fields": {"storage_key": storage_key, "error": str(cleanup_exc)}},
            )

    def get_document(self, document_id: UUID) -> tuple[Document, ExtractionJob | None]:
        """Fetch a tenant-owned document and its latest extraction job."""
        document = self._doc_repo.get_by_id(document_id)
        if document is None:
            raise DocumentNotFoundError(document_id)

        latest_job = self._session.execute(
            select(ExtractionJob)
            .where(
                ExtractionJob.tenant_id == self._context.tenant_id,
                ExtractionJob.document_id == document.id,
            )
            .order_by(ExtractionJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        return document, latest_job

    def extract_document_text(
        self, document_id: UUID
    ) -> tuple[Document, ExtractionJob, list[DocumentPage]]:
        """Validate PDF structure, extract embedded text per page, and persist results."""
        document, existing_job = self.get_document(document_id)
        now = datetime.now(UTC)

        if existing_job is not None and existing_job.status == "PENDING":
            job = existing_job
            job.status = "RUNNING"
            job.started_at = now
        else:
            job = ExtractionJob(
                tenant_id=self._context.tenant_id,
                document_id=document.id,
                status="RUNNING",
                started_at=now,
            )
            self._job_repo.add(job)

        document.extraction_status = "PROCESSING"
        self._session.flush()

        try:
            pdf_bytes = self._storage.read(document.storage_key)
        except OSError as exc:
            job.status = "FAILED"
            job.error_code = "STORAGE_FILE_MISSING"
            job.error_message = "Stored document file could not be read"
            job.completed_at = datetime.now(UTC)
            document.extraction_status = "FAILED"
            self._session.commit()
            raise IngestionError(
                "Stored document file is unavailable for extraction",
                status_code=500,
            ) from exc

        try:
            result = self._pdf_processor.extract(pdf_bytes)
        except PDFProcessingError as exc:
            job.status = "FAILED"
            job.error_code = exc.code
            job.error_message = exc.message
            job.completed_at = datetime.now(UTC)
            document.extraction_status = "FAILED"
            self._session.commit()
            raise DocumentValidationError(exc.message, status_code=422) from exc

        # Replace prior page rows atomically so repeated processing never duplicates pages.
        self._session.execute(
            delete(DocumentPage).where(
                DocumentPage.tenant_id == self._context.tenant_id,
                DocumentPage.document_id == document.id,
            )
        )

        persisted_pages: list[DocumentPage] = []
        for page_res in result.pages:
            page_row = DocumentPage(
                tenant_id=self._context.tenant_id,
                document_id=document.id,
                page_number=page_res.page_number,
                extraction_method=page_res.extraction_method,
                extracted_text=page_res.extracted_text,
                character_count=page_res.character_count,
                extraction_status=page_res.extraction_status,
                quality_status=page_res.quality_status,
                ocr_required=page_res.ocr_required,
                confidence_score=page_res.confidence_score,
                warnings=page_res.warnings,
                processed_at=page_res.processed_at,
            )
            self._page_repo.add(page_row)
            persisted_pages.append(page_row)

        ocr_pages_count = sum(1 for p in persisted_pages if p.ocr_required)
        document.page_count = result.page_count
        document.extraction_status = "OCR_REQUIRED" if ocr_pages_count > 0 else "EXTRACTED"

        job.status = "COMPLETED"
        job.ocr_pages_count = ocr_pages_count
        job.failed_pages_count = 0
        job.error_code = None
        job.error_message = None
        job.completed_at = datetime.now(UTC)

        self._session.commit()
        return document, job, persisted_pages

    def get_document_pages(self, document_id: UUID) -> tuple[Document, list[DocumentPage]]:
        """Fetch ordered page-level extraction results for a tenant-owned document."""
        document = self._doc_repo.get_by_id(document_id)
        if document is None:
            raise DocumentNotFoundError(document_id)

        pages = list(
            self._session.execute(
                select(DocumentPage)
                .where(
                    DocumentPage.tenant_id == self._context.tenant_id,
                    DocumentPage.document_id == document.id,
                )
                .order_by(DocumentPage.page_number.asc())
            )
            .scalars()
            .all()
        )
        return document, pages
