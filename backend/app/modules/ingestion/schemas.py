"""Pydantic schemas for document ingestion endpoints."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class ExtractionJobSummary(BaseModel):
    """Summary of an ingestion extraction job."""

    id: UUID
    status: str
    ocr_pages_count: int
    failed_pages_count: int
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class DocumentPageResponse(BaseModel):
    """Page-level extraction result with full provenance (embedded vs OCR vs final)."""

    id: UUID
    document_id: UUID
    page_number: int
    extraction_method: str
    embedded_text: str
    ocr_text: str | None = None
    extracted_text: str
    character_count: int
    extraction_status: str
    quality_status: str
    ocr_required: bool
    confidence_score: float | None = None
    ocr_metadata: dict[str, Any] | None = None
    warnings: list[str]
    processed_at: datetime


class DocumentPagesResponse(BaseModel):
    """Paginated/ordered list of extracted pages for a document."""

    document_id: UUID
    extraction_status: str
    page_count: int | None = None
    pages: list[DocumentPageResponse]


class ExtractionStatusResponse(BaseModel):
    """Current extraction status and latest job metadata for a document."""

    document_id: UUID
    extraction_status: str
    page_count: int | None = None
    latest_job: ExtractionJobSummary | None = None


class DocumentUploadResponse(BaseModel):
    """Response returned after uploading and persisting a PDF document."""

    document_id: UUID
    tenant_id: UUID
    vendor_id: UUID | None = None
    original_filename: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    extraction_status: str
    job: ExtractionJobSummary
    created_at: datetime


class DocumentDetailResponse(BaseModel):
    """Document metadata and latest extraction job status."""

    document_id: UUID
    tenant_id: UUID
    vendor_id: UUID | None = None
    original_filename: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    storage_backend: str
    extraction_status: str
    page_count: int | None = None
    latest_job: ExtractionJobSummary | None = None
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    """Paginated list of tenant-scoped documents."""

    items: list[DocumentDetailResponse]
    total: int
    limit: int
    offset: int
