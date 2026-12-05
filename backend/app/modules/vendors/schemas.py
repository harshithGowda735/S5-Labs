"""Pydantic v2 schemas for tenant-scoped vendor management."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

VendorStatus = Literal["ACTIVE", "INACTIVE", "ARCHIVED"]


class VendorCreateRequest(BaseModel):
    """Request payload for registering a new tenant-owned vendor."""

    name: str = Field(min_length=1, max_length=255)
    legal_name: str | None = Field(default=None, max_length=255)
    external_ref: str | None = Field(default=None, max_length=128)
    category: str | None = Field(default=None, max_length=100)
    status: VendorStatus = "ACTIVE"
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class VendorUpdateRequest(BaseModel):
    """Partial update payload for a tenant-owned vendor."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    legal_name: str | None = Field(default=None, max_length=255)
    external_ref: str | None = Field(default=None, max_length=128)
    category: str | None = Field(default=None, max_length=100)
    status: VendorStatus | None = None
    metadata_json: dict[str, Any] | None = None


class VendorResponse(BaseModel):
    """API representation of a tenant-owned vendor."""

    id: UUID
    tenant_id: UUID
    name: str
    legal_name: str | None
    external_ref: str | None
    category: str | None
    status: str
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class VendorListResponse(BaseModel):
    """Paginated list of tenant-owned vendors."""

    total: int
    vendors: list[VendorResponse]
