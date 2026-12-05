"""Document ingestion service: validation, SHA-256 deduplication, and persistence."""

import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any
from uuid import UUID

import fitz  # PyMuPDF
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.document import Document, DocumentPage, ExtractionJob
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository
from app.modules.ingestion.ocr import (
    EXTRACTION_METHOD_OCR,
    OCREngine,
    OCRError,
    render_pdf_page_to_png,
)
from app.modules.ingestion.pdf_processor import PDFProcessingError, PDFProcessor
from app.modules.ingestion.quality import QualityThresholds, TextQualityAssessor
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


@dataclass(slots=True)
class _WorkingPage:
    """In-memory page representation used during the transaction-free compute stage."""

    page_number: int
    extraction_method: str
    embedded_text: str
    ocr_text: str | None
    extracted_text: str
    character_count: int
    extraction_status: str
    quality_status: str
    ocr_required: bool
    confidence_score: float | None
    ocr_metadata: dict[str, Any] | None
    warnings: list[str]
    processed_at: datetime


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
        quality_assessor: TextQualityAssessor | None = None,
        ocr_engine: OCREngine | None = None,
        ocr_enabled: bool = True,
        ocr_render_dpi: int = 200,
        ocr_timeout_seconds: float = 15.0,
        ocr_min_confidence: float = 0.70,
        extraction_lease_seconds: float = 300.0,
    ) -> None:
        self._session = session
        self._storage = storage
        self._context = context
        self._max_upload_bytes = max_upload_size_mb * 1024 * 1024
        self._storage_backend = storage_backend
        self._quality_assessor = quality_assessor or TextQualityAssessor(QualityThresholds())
        self._pdf_processor = pdf_processor or PDFProcessor(quality_assessor=self._quality_assessor)
        self._ocr_engine = ocr_engine
        self._ocr_enabled = ocr_enabled
        self._ocr_render_dpi = ocr_render_dpi
        self._ocr_timeout_seconds = ocr_timeout_seconds
        self._ocr_min_confidence = ocr_min_confidence
        self._extraction_lease_seconds = extraction_lease_seconds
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

    def _acquire_document_lock(self, document_id: UUID, *, nowait: bool = True) -> Document:
        """Lock the tenant-owned Document row to serialize lease claim or persistence."""
        try:
            doc = self._session.execute(
                select(Document)
                .where(
                    Document.id == document_id,
                    Document.tenant_id == self._context.tenant_id,
                )
                .with_for_update(nowait=nowait)
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
        except OperationalError as exc:
            self._session.rollback()
            raise IngestionError(
                "Document extraction is already in progress",
                status_code=409,
            ) from exc

        if doc is None:
            raise DocumentNotFoundError(document_id)
        return doc

    def _claim_extraction_lease(
        self, document_id: UUID
    ) -> tuple[UUID, UUID, str, str, list[_WorkingPage]]:
        """Stage 1: Acquire short lock, claim lease, commit, and release DB connection."""
        document = self._acquire_document_lock(document_id, nowait=True)
        now = datetime.now(UTC)

        if (
            document.extraction_status == "PROCESSING"
            and document.processing_lease_id is not None
            and document.processing_lease_expires_at is not None
            and document.processing_lease_expires_at > now
        ):
            self._session.rollback()
            raise IngestionError(
                "Document extraction is already in progress",
                status_code=409,
            )

        prior_status = document.extraction_status
        storage_key = document.storage_key

        if prior_status == "PROCESSING":
            # Reclaiming an expired/abandoned processing lease: close stale RUNNING jobs.
            stale_jobs = (
                self._session.execute(
                    select(ExtractionJob).where(
                        ExtractionJob.tenant_id == self._context.tenant_id,
                        ExtractionJob.document_id == document.id,
                        ExtractionJob.status == "RUNNING",
                    )
                )
                .scalars()
                .all()
            )
            for stale_job in stale_jobs:
                stale_job.status = "FAILED"
                stale_job.error_code = "LEASE_EXPIRED"
                stale_job.error_message = "Previous extraction lease expired before completion"
                stale_job.completed_at = now

        existing_job = self._session.execute(
            select(ExtractionJob)
            .where(
                ExtractionJob.tenant_id == self._context.tenant_id,
                ExtractionJob.document_id == document.id,
            )
            .order_by(ExtractionJob.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()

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
            self._session.flush()

        lease_id = uuid.uuid4()
        document.extraction_status = "PROCESSING"
        document.processing_lease_id = lease_id
        document.processing_lease_expires_at = now + timedelta(
            seconds=self._extraction_lease_seconds
        )

        existing_pages = (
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
        working_pages = [
            _WorkingPage(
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
                ocr_metadata=dict(p.ocr_metadata) if p.ocr_metadata is not None else None,
                warnings=list(p.warnings),
                processed_at=p.processed_at,
            )
            for p in existing_pages
        ]

        job_id = job.id
        self._session.commit()
        return lease_id, job_id, storage_key, prior_status, working_pages

    def _persist_terminal_failure(
        self,
        *,
        document_id: UUID,
        job_id: UUID,
        lease_id: UUID,
        error_code: str,
        error_message: str,
    ) -> None:
        """Short transaction to record terminal failure only if lease is still held."""
        document = self._acquire_document_lock(document_id, nowait=False)
        if document.processing_lease_id != lease_id:
            self._session.rollback()
            return

        now = datetime.now(UTC)
        document.extraction_status = "FAILED"
        document.processing_lease_id = None
        document.processing_lease_expires_at = None

        job = self._session.execute(
            select(ExtractionJob).where(
                ExtractionJob.id == job_id,
                ExtractionJob.tenant_id == self._context.tenant_id,
            )
        ).scalar_one_or_none()
        if job is not None:
            job.status = "FAILED"
            job.error_code = error_code
            job.error_message = error_message
            job.completed_at = now

        self._session.commit()

    def _persist_extraction_results(
        self,
        *,
        document_id: UUID,
        job_id: UUID,
        lease_id: UUID,
        working_pages: list[_WorkingPage],
        page_count: int | None,
    ) -> tuple[Document, ExtractionJob, list[DocumentPage]]:
        """Stage 3: Verify lease ownership and persist pages/job/document atomically."""
        document = self._acquire_document_lock(document_id, nowait=False)
        if document.processing_lease_id != lease_id:
            self._session.rollback()
            raise IngestionError(
                "Processing lease lost; extraction superseded by another worker",
                status_code=409,
            )

        job = self._session.execute(
            select(ExtractionJob).where(
                ExtractionJob.id == job_id,
                ExtractionJob.tenant_id == self._context.tenant_id,
            )
        ).scalar_one()

        self._session.execute(
            delete(DocumentPage).where(
                DocumentPage.tenant_id == self._context.tenant_id,
                DocumentPage.document_id == document.id,
            )
        )
        persisted_pages: list[DocumentPage] = []
        for wp in working_pages:
            page_row = DocumentPage(
                tenant_id=self._context.tenant_id,
                document_id=document.id,
                page_number=wp.page_number,
                extraction_method=wp.extraction_method,
                embedded_text=wp.embedded_text,
                ocr_text=wp.ocr_text,
                extracted_text=wp.extracted_text,
                character_count=wp.character_count,
                extraction_status=wp.extraction_status,
                quality_status=wp.quality_status,
                ocr_required=wp.ocr_required,
                confidence_score=wp.confidence_score,
                ocr_metadata=wp.ocr_metadata,
                warnings=wp.warnings,
                processed_at=wp.processed_at,
            )
            self._page_repo.add(page_row)
            persisted_pages.append(page_row)

        if page_count is not None:
            document.page_count = page_count

        ocr_pages_count = sum(
            1
            for p in working_pages
            if p.extraction_method == EXTRACTION_METHOD_OCR
            and p.extraction_status in {"SUCCEEDED", "LOW_CONFIDENCE"}
        )
        failed_pages_count = sum(1 for p in working_pages if p.extraction_status == "FAILED")
        remaining_ocr_needed = any(
            p.ocr_required and p.extraction_status == "NEEDS_OCR" for p in working_pages
        )

        if failed_pages_count > 0:
            succeeded_any = any(
                p.extraction_status in {"SUCCEEDED", "LOW_CONFIDENCE"} for p in working_pages
            )
            document.extraction_status = "PARTIAL" if succeeded_any else "FAILED"
            job.status = "PARTIAL" if succeeded_any else "FAILED"
            job.error_code = "OCR_PAGE_ERRORS"
            job.error_message = f"{failed_pages_count} page(s) failed OCR processing"
        elif remaining_ocr_needed:
            document.extraction_status = "OCR_REQUIRED"
            job.status = "COMPLETED"
            job.error_code = None
            job.error_message = None
        else:
            document.extraction_status = "EXTRACTED"
            job.status = "COMPLETED"
            job.error_code = None
            job.error_message = None

        document.processing_lease_id = None
        document.processing_lease_expires_at = None
        job.ocr_pages_count = ocr_pages_count
        job.failed_pages_count = failed_pages_count
        job.completed_at = datetime.now(UTC)

        self._session.commit()
        return document, job, persisted_pages

    def extract_document_text(
        self, document_id: UUID, *, reprocess_ocr: bool = False
    ) -> tuple[Document, ExtractionJob, list[DocumentPage]]:
        """Run 3-stage extraction: lease claim, transaction-free compute, lease-checked persist."""
        lease_id, job_id, storage_key, prior_status, working_pages = self._claim_extraction_lease(
            document_id
        )

        # Stage 2: Transaction-free compute (storage read, PyMuPDF, conditional OCR).
        new_page_count: int | None = None
        try:
            try:
                pdf_bytes = self._storage.read(storage_key)
            except OSError as exc:
                self._persist_terminal_failure(
                    document_id=document_id,
                    job_id=job_id,
                    lease_id=lease_id,
                    error_code="STORAGE_FILE_MISSING",
                    error_message="Stored document file could not be read",
                )
                raise IngestionError(
                    "Stored document file is unavailable for extraction",
                    status_code=500,
                ) from exc

            # Phase A: Run PyMuPDF embedded-text extraction if no pages exist or prior run failed.
            if not working_pages or prior_status == "FAILED":
                try:
                    result = self._pdf_processor.extract(pdf_bytes)
                except PDFProcessingError as exc:
                    self._persist_terminal_failure(
                        document_id=document_id,
                        job_id=job_id,
                        lease_id=lease_id,
                        error_code=exc.code,
                        error_message=exc.message,
                    )
                    raise DocumentValidationError(exc.message, status_code=422) from exc

                working_pages = [
                    _WorkingPage(
                        page_number=page_res.page_number,
                        extraction_method=page_res.extraction_method,
                        embedded_text=page_res.extracted_text,
                        ocr_text=None,
                        extracted_text=page_res.extracted_text,
                        character_count=page_res.character_count,
                        extraction_status=page_res.extraction_status,
                        quality_status=page_res.quality_status,
                        ocr_required=page_res.ocr_required,
                        confidence_score=page_res.confidence_score,
                        ocr_metadata=None,
                        warnings=list(page_res.warnings),
                        processed_at=page_res.processed_at,
                    )
                    for page_res in result.pages
                ]
                new_page_count = result.page_count

            # Phase B: Conditional OCR only on eligible pages (never on passing DIRECT_TEXT pages).
            eligible_pages = [
                page
                for page in working_pages
                if (
                    (page.ocr_required and page.extraction_status in {"NEEDS_OCR", "FAILED"})
                    or (
                        reprocess_ocr
                        and (page.ocr_required or page.extraction_method == EXTRACTION_METHOD_OCR)
                    )
                )
            ]

            if eligible_pages and self._ocr_enabled and self._ocr_engine is not None:
                fitz_doc: fitz.Document | None = None
                try:
                    fitz_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                    for page in eligible_pages:
                        self._run_ocr_for_page(fitz_doc, page)
                finally:
                    if fitz_doc is not None:
                        fitz_doc.close()
        except IngestionError:
            raise
        except Exception as exc:
            self._persist_terminal_failure(
                document_id=document_id,
                job_id=job_id,
                lease_id=lease_id,
                error_code="EXTRACTION_UNEXPECTED_ERROR",
                error_message=exc.__class__.__name__,
            )
            raise

        # Stage 3: Verify lease still belongs to this worker and persist atomically.
        return self._persist_extraction_results(
            document_id=document_id,
            job_id=job_id,
            lease_id=lease_id,
            working_pages=working_pages,
            page_count=new_page_count,
        )

    def _run_ocr_for_page(self, fitz_doc: fitz.Document, page: _WorkingPage) -> None:
        """Render one page, invoke OCREngine, and update provenance safely."""
        assert self._ocr_engine is not None
        now = datetime.now(UTC)
        try:
            png_bytes = render_pdf_page_to_png(fitz_doc, page.page_number, self._ocr_render_dpi)
            ocr_res = self._ocr_engine.extract_text(
                png_bytes, timeout_seconds=self._ocr_timeout_seconds
            )
        except OCRError as exc:
            # Policy: clear stale OCR-derived output and restore embedded-text fallback
            # so a FAILED page never exposes stale SUCCEEDED OCR text/quality metadata.
            fallback_assessment = self._quality_assessor.assess(page.embedded_text)
            warnings = list(page.warnings)
            warnings.append(f"OCR failed ({exc.code}): {exc.message}")
            page.extraction_method = EXTRACTION_METHOD_OCR
            page.extraction_status = "FAILED"
            page.ocr_text = None
            page.extracted_text = page.embedded_text
            page.character_count = fallback_assessment.character_count
            page.quality_status = fallback_assessment.quality_status
            page.ocr_required = True
            page.confidence_score = None
            page.ocr_metadata = None
            page.warnings = warnings
            page.processed_at = now
            return

        assessment = self._quality_assessor.assess(
            ocr_res.text,
            extra_warnings=ocr_res.warnings,
        )
        page.extraction_method = EXTRACTION_METHOD_OCR
        page.ocr_text = ocr_res.text
        page.extracted_text = ocr_res.text
        page.character_count = assessment.character_count
        page.quality_status = assessment.quality_status
        page.confidence_score = ocr_res.confidence
        page.ocr_metadata = {
            "duration_ms": ocr_res.duration_ms,
            "regions_count": len(ocr_res.regions),
            "regions": [
                {"text": r.text, "confidence": r.confidence, "bbox": r.bbox}
                for r in ocr_res.regions
            ],
        }
        page.processed_at = now

        low_conf = ocr_res.confidence is not None and ocr_res.confidence < self._ocr_min_confidence
        warnings = list(assessment.warnings)
        if low_conf:
            warnings.append(
                f"OCR mean confidence ({ocr_res.confidence:.2f}) below threshold "
                f"({self._ocr_min_confidence:.2f}); human review required."
            )
        page.warnings = warnings

        if assessment.quality_status in {"EMPTY", "GARBLED", "LOW_TEXT"} or low_conf:
            page.extraction_status = "LOW_CONFIDENCE"
            page.ocr_required = assessment.quality_status == "EMPTY"
        else:
            page.extraction_status = "SUCCEEDED"
            page.ocr_required = False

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
