"""Pydantic v2 schemas for SaaS usage snapshot CSV imports and history."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class UsageImportRowError(BaseModel):
    """Row-level usage CSV validation error."""

    row_number: int
    error: str


class UsageImportBatchResponse(BaseModel):
    """Summary of a usage CSV import batch."""

    id: UUID
    tenant_id: UUID
    source_filename: str
    total_rows: int
    imported_rows: int
    invalid_rows: int
    status: str
    errors: list[UsageImportRowError]
    created_at: datetime


class UsageSnapshotResponse(BaseModel):
    """API representation of a historical SaaS usage snapshot."""

    id: UUID
    tenant_id: UUID
    vendor_id: UUID
    import_batch_id: UUID
    row_number: int
    product_name: str
    purchased_seats: int
    assigned_seats: int
    active_users: int
    dormant_users: int
    snapshot_date: date
    created_at: datetime


class UsageImportResponse(BaseModel):
    """Response returned after importing a usage CSV."""

    batch: UsageImportBatchResponse
    snapshots: list[UsageSnapshotResponse]


class UsageSnapshotListResponse(BaseModel):
    """Filtered list of historical tenant-owned usage snapshots."""

    total: int
    snapshots: list[UsageSnapshotResponse]
