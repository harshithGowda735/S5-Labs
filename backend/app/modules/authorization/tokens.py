"""Ed25519 signed authorization token serialization and cryptographic verification."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, ValidationError

from app.modules.authorization.keys import KeyManagementProvider


class TokenVerificationError(Exception):
    """Typed domain error raised when Ed25519 token verification fails."""

    def __init__(
        self, message: str, *, code: str = "INVALID_TOKEN", status_code: int = 403
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class AuthorizationClaims(BaseModel):
    """Canonical signed claims inside an Ed25519 authorization token."""

    authorization_id: UUID
    tenant_id: UUID
    actor_id: str
    decision_id: UUID
    approval_id: UUID | None = None
    action_type: str
    vendor_id: UUID | None = None
    resource_type: str
    resource_id: str
    payload_hash: str
    context_hash: str
    key_id: str
    nonce: str
    issued_at: datetime
    expires_at: datetime


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def compute_canonical_sha256(obj: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hex digest for payloads or transaction context."""
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def sign_authorization_claims(
    *, claims: AuthorizationClaims, private_key: Ed25519PrivateKey
) -> str:
    """Serialize canonical JSON claims and sign them with an Ed25519 private key."""
    payload_dict = claims.model_dump(mode="json")
    canonical_bytes = json.dumps(payload_dict, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    signature_bytes = private_key.sign(canonical_bytes)
    return f"{_b64url_encode(canonical_bytes)}.{_b64url_encode(signature_bytes)}"


def verify_signed_authorization_token(
    *,
    signed_token: str,
    key_provider: KeyManagementProvider,
    now: datetime | None = None,
) -> AuthorizationClaims:
    """Verify Ed25519 signature, key_id, and expiry; return parsed AuthorizationClaims."""
    parts = signed_token.strip().split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise TokenVerificationError(
            "Malformed authorization token format.", code="MALFORMED_TOKEN"
        )

    try:
        payload_bytes = _b64url_decode(parts[0])
        sig_bytes = _b64url_decode(parts[1])
        claims = AuthorizationClaims.model_validate_json(payload_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, ValidationError) as exc:
        raise TokenVerificationError(
            "Authorization token payload is malformed.", code="MALFORMED_TOKEN"
        ) from exc

    public_key = key_provider.get_public_key(claims.key_id)
    if public_key is None:
        raise TokenVerificationError(
            f"Unknown or revoked signing key '{claims.key_id}'.",
            code="UNKNOWN_OR_REVOKED_KEY",
        )

    try:
        public_key.verify(sig_bytes, payload_bytes)
    except InvalidSignature as exc:
        raise TokenVerificationError(
            "Authorization token signature verification failed.",
            code="INVALID_TOKEN_SIGNATURE",
        ) from exc

    current_time = now or datetime.now(UTC)
    if claims.expires_at <= claims.issued_at:
        raise TokenVerificationError(
            "Authorization token has invalid validity window.",
            code="INVALID_TOKEN_WINDOW",
        )
    if claims.expires_at <= current_time:
        raise TokenVerificationError(
            "Authorization token has expired.",
            code="TOKEN_EXPIRED",
        )

    return claims
