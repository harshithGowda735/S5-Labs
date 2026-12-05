"""Document ingestion service: validation, SHA-256 deduplication, and persistence."""

import hashlib
import logging
import re
import uuid
from pathlib import PurePosixPath, PureWindowsPath
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.document import Document, ExtractionJob
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository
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
    ) -> None:
        self._session = session
        self._storage = storage
        self._context = context
        self._max_upload_bytes = max_upload_size_mb * 1024 * 1024
        self._storage_backend = storage_backend
        self._doc_repo = TenantScopedRepository(session=session, model=Document, context=context)
        self._job_repo = TenantScopedRepository(
            session=session, model=ExtractionJob, context=context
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
