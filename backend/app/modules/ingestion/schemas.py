"""Pydantic schemas for document ingestion endpoints."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ExtractionJobSummary(BaseModel):
    """Summary of an ingestion extraction job."""

    id: UUID
    status: str
    ocr_pages_count: int
    failed_pages_count: int
    error_code: str | None = None
    created_at: datetime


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
