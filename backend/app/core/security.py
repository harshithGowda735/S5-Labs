"""JWT access-token verification primitives.

Note: S5 separates user JWT access-token authentication (handled here) from
Ed25519 authorization envelopes (Phase 6). No IdP or token-issuance endpoint
is implemented in P1-003; `JWTVerifier` abstracts token verification so an
external IdP (e.g., JWKS/RS256) can be plugged in later without changing callers.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from pydantic import BaseModel, Field, ValidationError, field_validator


class TokenVerificationError(Exception):
    """Raised when a bearer JWT fails signature, claim, or header validation."""


class TokenClaims(BaseModel):
    """Validated claims extracted from an S5 access JWT."""

    sub: UUID
    tenant_id: UUID
    iss: str
    aud: str
    exp: int
    iat: int | None = None
    token_type: Literal["access"]
    jti: str = Field(min_length=1)

    @field_validator("jti")
    @classmethod
    def validate_jti_not_blank(cls, value: str) -> str:
        """Reject empty or whitespace-only token identifiers."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("jti must not be empty or whitespace")
        return stripped


class JWTVerifier(Protocol):
    """Protocol for verifying incoming bearer access tokens."""

    def verify_access_token(self, token: str) -> TokenClaims:
        """Verify token signature and claims, or raise TokenVerificationError."""
        ...


class PyJWTVerifier:
    """Strict PyJWT-based access token verifier with explicit algorithm allowlist."""

    def __init__(
        self,
        *,
        secret_key: str | None,
        issuer: str,
        audience: str,
        allowed_algorithms: list[str],
    ) -> None:
        self._secret_key = secret_key
        self._issuer = issuer
        self._audience = audience
        self._allowed_algorithms = [alg for alg in allowed_algorithms if alg.lower() != "none"]

    def verify_access_token(self, token: str) -> TokenClaims:
        """Validate header, signature, expiry, issuer, audience, and required claims."""
        if not self._secret_key:
            raise TokenVerificationError("JWT verification key is not configured")
        if not self._allowed_algorithms:
            raise TokenVerificationError("No permitted JWT algorithms configured")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise TokenVerificationError("Malformed JWT header") from exc

        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in self._allowed_algorithms:
            raise TokenVerificationError("Unsupported JWT algorithm")

        try:
            payload = jwt.decode(
                token,
                self._secret_key,
                algorithms=self._allowed_algorithms,
                issuer=self._issuer,
                audience=self._audience,
                options={
                    "require": ["exp", "iss", "aud", "sub", "tenant_id", "token_type", "jti"],
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
            return TokenClaims.model_validate(payload)
        except jwt.ExpiredSignatureError as exc:
            raise TokenVerificationError("Token has expired") from exc
        except jwt.InvalidIssuerError as exc:
            raise TokenVerificationError("Invalid token issuer") from exc
        except jwt.InvalidAudienceError as exc:
            raise TokenVerificationError("Invalid token audience") from exc
        except jwt.PyJWTError as exc:
            raise TokenVerificationError("Invalid access token") from exc
        except ValidationError as exc:
            raise TokenVerificationError("Invalid token claims") from exc


class Argon2PasswordHasher:
    """Argon2id password hashing and verification wrapper."""

    def __init__(self) -> None:
        """Initialize Argon2id PasswordHasher with safe defaults."""
        self._hasher = PasswordHasher()

    def hash_password(self, password: str) -> str:
        """Hash a plaintext password using Argon2id."""
        return self._hasher.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        """Verify a plaintext password against a stored Argon2id hash."""
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        """Return True if the stored hash parameters should be upgraded."""
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True


def issue_access_token(
    *,
    user_id: UUID,
    tenant_id: UUID,
    secret_key: str,
    issuer: str,
    audience: str,
    ttl_seconds: int,
    algorithm: str = "HS256",
    now: datetime | None = None,
) -> tuple[str, TokenClaims]:
    """Issue a signed JWT access token and return (encoded_jwt, claims)."""
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)
    jti = str(uuid4())
    claims = TokenClaims(
        sub=user_id,
        tenant_id=tenant_id,
        iss=issuer,
        aud=audience,
        exp=int(expires_at.timestamp()),
        iat=int(issued_at.timestamp()),
        token_type="access",
        jti=jti,
    )
    payload: dict[str, object] = {
        "sub": str(claims.sub),
        "tenant_id": str(claims.tenant_id),
        "iss": claims.iss,
        "aud": claims.aud,
        "exp": claims.exp,
        "iat": claims.iat,
        "token_type": claims.token_type,
        "jti": claims.jti,
    }
    token = jwt.encode(payload, secret_key, algorithm=algorithm)
    return token, claims
