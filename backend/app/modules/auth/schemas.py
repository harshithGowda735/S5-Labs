"""Pydantic v2 request and response schemas for Phase 12 authentication."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    """Email and password login request payload."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=512)
    tenant_slug: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        """Trim and lowercase email addresses."""
        normalized = value.strip().lower()
        if "@" not in normalized or len(normalized) < 3:
            raise ValueError("Invalid email address")
        return normalized

    @field_validator("tenant_slug")
    @classmethod
    def normalize_tenant_slug(cls, value: str | None) -> str | None:
        """Trim and lowercase optional tenant slug."""
        if value is None:
            return None
        stripped = value.strip().lower()
        return stripped or None


class AuthUserSummary(BaseModel):
    """Non-sensitive authenticated user and tenant summary."""

    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    tenant_name: str
    tenant_slug: str
    subject: str


class TokenResponse(BaseModel):
    """Access token response returned on login and refresh."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    session_id: UUID
    user: AuthUserSummary


class UserProvisionRequest(BaseModel):
    """Controlled tenant-scoped user provisioning payload."""

    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        """Trim and lowercase email addresses."""
        normalized = value.strip().lower()
        if "@" not in normalized or len(normalized) < 3:
            raise ValueError("Invalid email address")
        return normalized

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        """Trim full name and reject blank values."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("Full name must not be blank")
        return stripped


class UserProvisionResponse(BaseModel):
    """Non-sensitive provisioned user response."""

    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    status: str


class SessionSummary(BaseModel):
    """Sanitized session metadata for the authenticated user."""

    session_id: UUID
    token_family_id: UUID
    status: str
    issued_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    client_ip: str | None = None
    user_agent: str | None = None


class SessionListResponse(BaseModel):
    """List of sessions belonging to the authenticated user."""

    sessions: list[SessionSummary]


class LogoutResponse(BaseModel):
    """Confirmation of session and access token revocation."""

    revoked: bool
    session_id: UUID | None = None
