"""Pydantic v2 schemas for spend CSV import and spend record retrieval."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

PaymentStatus = Literal["PENDING", "PAID", "OVERDUE", "DISPUTED", "VOID"]


class ImportRowError(BaseModel):
    """Row-level CSV validation error without corrupting valid rows."""

    row_number: int
    error: str


class SpendImportBatchResponse(BaseModel):
    """Summary of a spend CSV import batch."""

    id: UUID
    tenant_id: UUID
    source_filename: str
    source_type: str
    total_rows: int
    imported_rows: int
    duplicate_rows: int
    invalid_rows: int
    status: str
    errors: list[ImportRowError]
    created_at: datetime


class SpendRecordResponse(BaseModel):
    """API representation of an imported spend/invoice record."""

    id: UUID
    tenant_id: UUID
    vendor_id: UUID
    import_batch_id: UUID
    row_number: int
    vendor_name_raw: str
    invoice_number: str
    amount_minor: int
    currency: str
    invoice_date: date
    due_date: date | None
    payment_status: str
    source_system: str
    duplicate_fingerprint: str
    is_potential_duplicate: bool
    duplicate_of_record_id: UUID | None
    created_at: datetime


class SpendImportResponse(BaseModel):
    """Response returned after importing a spend CSV."""

    batch: SpendImportBatchResponse
    records: list[SpendRecordResponse]


class SpendRecordListResponse(BaseModel):
    """Filtered list of tenant-owned spend records."""

    total: int
    records: list[SpendRecordResponse]
