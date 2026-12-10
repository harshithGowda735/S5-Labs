"""Authentication, Argon2id credential verification, lockout, and session rotation service."""

from __future__ import annotations

import hashlib
import logging
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import Argon2PasswordHasher, issue_access_token
from app.database.models.auth import RevokedAccessToken, UserCredential, UserSession
from app.database.models.tenant import Tenant
from app.database.models.user import User
from app.modules.auth.schemas import AuthUserSummary

logger = logging.getLogger("s5.auth")

# Pre-computed dummy Argon2id hash to equalize timing when user does not exist.
_DUMMY_ARGON2_HASH = Argon2PasswordHasher().hash_password("s5-dummy-timing-constant-password")


class AuthError(Exception):
    """Base domain error for authentication and session failures."""


class InvalidCredentialsError(AuthError):
    """Raised when email or password is invalid (generic message)."""


class AccountLockedError(AuthError):
    """Raised when an account is temporarily locked after repeated failed attempts."""


class AccountDisabledError(AuthError):
    """Raised when the user or tenant is inactive."""


class RateLimitExceededError(AuthError):
    """Raised when login/refresh attempts exceed the configured sliding window."""


class InvalidRefreshTokenError(AuthError):
    """Raised when a refresh token is missing, unknown, expired, or revoked."""


class RefreshTokenReuseError(AuthError):
    """Raised when a previously rotated/revoked refresh token is replayed."""


class UserAlreadyExistsError(AuthError):
    """Raised when provisioning a duplicate email within the same tenant."""


class SessionNotFoundError(AuthError):
    """Raised when revoking a session that does not exist for the caller."""


class WeakPasswordError(AuthError):
    """Raised when a password violates minimum strength requirements."""


@dataclass(frozen=True)
class LoginResult:
    """Issued access token, opaque refresh token, and user summary."""

    access_token: str
    refresh_token: str
    expires_in: int
    session_id: UUID
    user: AuthUserSummary


class LoginRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for auth endpoints."""

    def __init__(self) -> None:
        """Initialize the sliding-window store."""
        self._lock = threading.Lock()
        self._attempts: dict[str, deque[float]] = {}

    def check_and_record(self, key: str, *, max_attempts: int, window_seconds: int) -> None:
        """Record an attempt and raise RateLimitExceededError if limit is exceeded."""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._attempts.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_attempts:
                raise RateLimitExceededError(
                    "Too many authentication attempts. Please try again later."
                )
            bucket.append(now)

    def reset(self, key: str) -> None:
        """Clear recorded attempts for a key (e.g. after successful login)."""
        with self._lock:
            self._attempts.pop(key, None)


def hash_refresh_token(raw_token: str) -> str:
    """Compute the SHA-256 hex digest stored in PostgreSQL for an opaque refresh token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> str:
    """Generate a high-entropy URL-safe opaque refresh token."""
    return secrets.token_urlsafe(48)


class AuthService:
    """Core authentication and session lifecycle service."""

    def __init__(
        self,
        settings: Settings,
        password_hasher: Argon2PasswordHasher | None = None,
    ) -> None:
        """Initialize AuthService with application settings and Argon2id hasher."""
        self._settings = settings
        self._hasher = password_hasher or Argon2PasswordHasher()

    def _require_jwt_secret(self) -> str:
        """Return configured JWT signing secret or fail closed."""
        if not self._settings.JWT_SECRET_KEY:
            raise RuntimeError("JWT_SECRET_KEY must be configured to issue access tokens")
        return self._settings.JWT_SECRET_KEY

    def _build_user_summary(self, user: User, tenant: Tenant) -> AuthUserSummary:
        """Construct non-sensitive user summary matching frontend AuthenticatedMe."""
        return AuthUserSummary(
            user_id=user.id,
            tenant_id=tenant.id,
            email=user.email,
            full_name=user.full_name,
            tenant_name=tenant.name,
            tenant_slug=tenant.slug,
            subject=str(user.id),
        )

    def _revoke_jti(
        self,
        session: Session,
        *,
        jti: str,
        tenant_id: UUID,
        user_id: UUID,
        expires_at: datetime,
        now: datetime,
    ) -> None:
        """Idempotently record a revoked access token JTI in PostgreSQL or SQLite."""
        dialect = session.bind.dialect.name if session.bind is not None else ""
        if dialect == "postgresql":
            stmt = (
                pg_insert(RevokedAccessToken)
                .values(
                    jti=jti,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    expires_at=expires_at,
                    revoked_at=now,
                )
                .on_conflict_do_nothing(index_elements=["jti"])
            )
            session.execute(stmt)
            return

        existing = session.execute(
            select(RevokedAccessToken.jti).where(RevokedAccessToken.jti == jti)
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                RevokedAccessToken(
                    jti=jti,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    expires_at=expires_at,
                    revoked_at=now,
                )
            )

    def _revoke_token_family(
        self,
        session: Session,
        *,
        token_family_id: UUID,
        reason: str,
        now: datetime,
    ) -> None:
        """Revoke all active sessions in a token family and denylist their access JTIs."""
        family_sessions = (
            session.execute(
                select(UserSession).where(UserSession.token_family_id == token_family_id)
            )
            .scalars()
            .all()
        )
        access_ttl = timedelta(seconds=self._settings.JWT_ACCESS_TOKEN_TTL_SECONDS)
        for fam_session in family_sessions:
            self._revoke_jti(
                session,
                jti=fam_session.current_jti,
                tenant_id=fam_session.tenant_id,
                user_id=fam_session.user_id,
                expires_at=fam_session.issued_at + access_ttl,
                now=now,
            )
            if fam_session.status == "ACTIVE":
                fam_session.status = "REVOKED"
                fam_session.revoked_at = now
                fam_session.revocation_reason = reason
        session.flush()

    def provision_user(
        self,
        session: Session,
        *,
        tenant_id: UUID,
        email: str,
        full_name: str,
        password: str,
    ) -> User:
        """Create a tenant-scoped User and Argon2id UserCredential."""
        normalized_email = email.strip().lower()
        if len(password) < 12:
            raise WeakPasswordError("Password must be at least 12 characters long")

        tenant = session.execute(
            select(Tenant).where(Tenant.id == tenant_id)
        ).scalar_one_or_none()
        if tenant is None or tenant.status != "ACTIVE":
            raise AccountDisabledError("Tenant is inactive or unavailable")

        existing = session.execute(
            select(User).where(User.tenant_id == tenant_id, User.email == normalized_email)
        ).scalar_one_or_none()
        if existing is not None:
            raise UserAlreadyExistsError("A user with this email already exists in the tenant")

        now = datetime.now(UTC)
        user = User(
            tenant_id=tenant_id,
            email=normalized_email,
            full_name=full_name.strip(),
            status="ACTIVE",
        )
        session.add(user)
        session.flush()

        credential = UserCredential(
            tenant_id=tenant_id,
            user_id=user.id,
            password_hash=self._hasher.hash_password(password),
            password_updated_at=now,
            failed_login_attempts=0,
            locked_until=None,
        )
        session.add(credential)
        session.flush()

        logger.info(
            "Provisioned user credential",
            extra={
                "extra_fields": {
                    "tenant_id": str(tenant_id),
                    "user_id": str(user.id),
                }
            },
        )
        return user

    def login(
        self,
        session: Session,
        *,
        email: str,
        password: str,
        tenant_slug: str | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> LoginResult:
        """Authenticate email/password, enforce lockout, and issue access + refresh tokens."""
        normalized_email = email.strip().lower()
        now = datetime.now(UTC)

        query = (
            select(User, Tenant, UserCredential)
            .join(Tenant, Tenant.id == User.tenant_id)
            .join(UserCredential, UserCredential.user_id == User.id)
            .where(User.email == normalized_email)
        )
        if tenant_slug is not None:
            query = query.where(Tenant.slug == tenant_slug.strip().lower())

        rows = session.execute(query).all()
        if len(rows) != 1:
            # Equalize timing even when email does not exist or is ambiguous without tenant_slug.
            self._hasher.verify_password(password, _DUMMY_ARGON2_HASH)
            raise InvalidCredentialsError("Invalid email or password")

        user, tenant, credential = rows[0]

        if credential.locked_until is not None:
            locked_until = (
                credential.locked_until.replace(tzinfo=UTC)
                if credential.locked_until.tzinfo is None
                else credential.locked_until
            )
            if locked_until > now:
                raise AccountLockedError(
                    "Account is temporarily locked due to repeated failed sign-in attempts"
                )
            # Lockout window elapsed; reset counter.
            credential.locked_until = None
            credential.failed_login_attempts = 0

        if not self._hasher.verify_password(password, credential.password_hash):
            updated_attempts = session.execute(
                update(UserCredential)
                .where(UserCredential.id == credential.id)
                .values(failed_login_attempts=UserCredential.failed_login_attempts + 1)
                .returning(UserCredential.failed_login_attempts)
            ).scalar_one()
            if updated_attempts >= self._settings.AUTH_MAX_FAILED_ATTEMPTS:
                session.execute(
                    update(UserCredential)
                    .where(UserCredential.id == credential.id)
                    .values(
                        locked_until=now + timedelta(seconds=self._settings.AUTH_LOCKOUT_SECONDS)
                    )
                )
            session.flush()
            logger.warning(
                "Failed login attempt",
                extra={
                    "extra_fields": {
                        "tenant_id": str(tenant.id),
                        "user_id": str(user.id),
                        "failed_attempts": updated_attempts,
                        "client_ip": client_ip,
                    }
                },
            )
            raise InvalidCredentialsError("Invalid email or password")

        if user.status != "ACTIVE" or tenant.status != "ACTIVE":
            raise AccountDisabledError("Account or tenant is inactive")

        # Upgrade Argon2id parameters transparently if needed.
        if self._hasher.needs_rehash(credential.password_hash):
            credential.password_hash = self._hasher.hash_password(password)
            credential.password_updated_at = now

        credential.failed_login_attempts = 0
        credential.locked_until = None

        access_token, claims = issue_access_token(
            user_id=user.id,
            tenant_id=tenant.id,
            secret_key=self._require_jwt_secret(),
            issuer=self._settings.JWT_ISSUER,
            audience=self._settings.JWT_AUDIENCE,
            ttl_seconds=self._settings.JWT_ACCESS_TOKEN_TTL_SECONDS,
            algorithm=self._settings.JWT_ALLOWED_ALGORITHMS[0],
            now=now,
        )
        raw_refresh = generate_refresh_token()
        session_row = UserSession(
            tenant_id=tenant.id,
            user_id=user.id,
            token_family_id=uuid4(),
            refresh_token_hash=hash_refresh_token(raw_refresh),
            current_jti=claims.jti,
            status="ACTIVE",
            parent_session_id=None,
            issued_at=now,
            expires_at=now + timedelta(seconds=self._settings.REFRESH_TOKEN_TTL_SECONDS),
            client_ip=client_ip[:64] if client_ip else None,
            user_agent=user_agent[:255] if user_agent else None,
        )
        session.add(session_row)
        session.flush()

        logger.info(
            "User signed in",
            extra={
                "extra_fields": {
                    "tenant_id": str(tenant.id),
                    "user_id": str(user.id),
                    "session_id": str(session_row.id),
                }
            },
        )
        return LoginResult(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=self._settings.JWT_ACCESS_TOKEN_TTL_SECONDS,
            session_id=session_row.id,
            user=self._build_user_summary(user, tenant),
        )

    def refresh_session(
        self,
        session: Session,
        *,
        raw_refresh_token: str,
        client_ip: str | None = None,
        user_agent: str | None = None,
    ) -> LoginResult:
        """Atomically rotate a refresh token and detect replay/reuse across the family."""
        if not raw_refresh_token:
            raise InvalidRefreshTokenError("Refresh session is invalid or expired")

        token_hash = hash_refresh_token(raw_refresh_token)
        now = datetime.now(UTC)

        # Atomic conditional update prevents concurrent double-rotation race conditions.
        rotated_stmt = (
            update(UserSession)
            .where(
                UserSession.refresh_token_hash == token_hash,
                UserSession.status == "ACTIVE",
                UserSession.expires_at > now,
            )
            .values(
                status="ROTATED",
                revoked_at=now,
                revocation_reason="rotated",
            )
            .returning(UserSession)
        )
        prior_session = session.execute(rotated_stmt).scalar_one_or_none()

        if prior_session is None:
            existing = session.execute(
                select(UserSession).where(UserSession.refresh_token_hash == token_hash)
            ).scalar_one_or_none()
            if existing is None:
                raise InvalidRefreshTokenError("Refresh session is invalid or expired")

            expires_at = (
                existing.expires_at.replace(tzinfo=UTC)
                if existing.expires_at.tzinfo is None
                else existing.expires_at
            )
            if existing.status == "ACTIVE" and expires_at <= now:
                existing.status = "EXPIRED"
                session.flush()
                raise InvalidRefreshTokenError("Refresh session is invalid or expired")

            # Token was already ROTATED or REVOKED -> replay/reuse detected!
            logger.warning(
                "Refresh token reuse detected; revoking token family",
                extra={
                    "extra_fields": {
                        "tenant_id": str(existing.tenant_id),
                        "user_id": str(existing.user_id),
                        "token_family_id": str(existing.token_family_id),
                    }
                },
            )
            self._revoke_token_family(
                session,
                token_family_id=existing.token_family_id,
                reason="refresh_token_reuse_detected",
                now=now,
            )
            raise RefreshTokenReuseError("Refresh session was revoked due to token reuse")

        user = session.execute(
            select(User).where(
                User.id == prior_session.user_id,
                User.tenant_id == prior_session.tenant_id,
            )
        ).scalar_one_or_none()
        tenant = session.execute(
            select(Tenant).where(Tenant.id == prior_session.tenant_id)
        ).scalar_one_or_none()
        if user is None or tenant is None or user.status != "ACTIVE" or tenant.status != "ACTIVE":
            self._revoke_token_family(
                session,
                token_family_id=prior_session.token_family_id,
                reason="account_disabled",
                now=now,
            )
            raise AccountDisabledError("Account or tenant is inactive")

        access_token, claims = issue_access_token(
            user_id=user.id,
            tenant_id=tenant.id,
            secret_key=self._require_jwt_secret(),
            issuer=self._settings.JWT_ISSUER,
            audience=self._settings.JWT_AUDIENCE,
            ttl_seconds=self._settings.JWT_ACCESS_TOKEN_TTL_SECONDS,
            algorithm=self._settings.JWT_ALLOWED_ALGORITHMS[0],
            now=now,
        )
        new_raw_refresh = generate_refresh_token()
        new_session = UserSession(
            tenant_id=tenant.id,
            user_id=user.id,
            token_family_id=prior_session.token_family_id,
            refresh_token_hash=hash_refresh_token(new_raw_refresh),
            current_jti=claims.jti,
            status="ACTIVE",
            parent_session_id=prior_session.id,
            issued_at=now,
            expires_at=now + timedelta(seconds=self._settings.REFRESH_TOKEN_TTL_SECONDS),
            client_ip=client_ip[:64] if client_ip else prior_session.client_ip,
            user_agent=user_agent[:255] if user_agent else prior_session.user_agent,
        )
        session.add(new_session)
        session.flush()

        return LoginResult(
            access_token=access_token,
            refresh_token=new_raw_refresh,
            expires_in=self._settings.JWT_ACCESS_TOKEN_TTL_SECONDS,
            session_id=new_session.id,
            user=self._build_user_summary(user, tenant),
        )

    def logout(
        self,
        session: Session,
        *,
        raw_refresh_token: str | None,
        access_jti: str | None = None,
        tenant_id: UUID | None = None,
        user_id: UUID | None = None,
    ) -> UUID | None:
        """Revoke the active session family and current access token JTI."""
        now = datetime.now(UTC)
        revoked_session_id: UUID | None = None

        if raw_refresh_token:
            token_hash = hash_refresh_token(raw_refresh_token)
            existing = session.execute(
                select(UserSession).where(UserSession.refresh_token_hash == token_hash)
            ).scalar_one_or_none()
            if existing is not None:
                revoked_session_id = existing.id
                self._revoke_token_family(
                    session,
                    token_family_id=existing.token_family_id,
                    reason="user_logout",
                    now=now,
                )

        if access_jti and tenant_id is not None and user_id is not None:
            self._revoke_jti(
                session,
                jti=access_jti,
                tenant_id=tenant_id,
                user_id=user_id,
                expires_at=now + timedelta(seconds=self._settings.JWT_ACCESS_TOKEN_TTL_SECONDS),
                now=now,
            )
            if revoked_session_id is None:
                matching_session = session.execute(
                    select(UserSession).where(
                        UserSession.current_jti == access_jti,
                        UserSession.tenant_id == tenant_id,
                        UserSession.user_id == user_id,
                    )
                ).scalar_one_or_none()
                if matching_session is not None:
                    revoked_session_id = matching_session.id
                    self._revoke_token_family(
                        session,
                        token_family_id=matching_session.token_family_id,
                        reason="user_logout",
                        now=now,
                    )
            session.flush()

        return revoked_session_id

    def list_sessions(
        self,
        session: Session,
        *,
        tenant_id: UUID,
        user_id: UUID,
    ) -> list[UserSession]:
        """Return sessions belonging strictly to the authenticated user & tenant."""
        return list(
            session.execute(
                select(UserSession)
                .where(UserSession.tenant_id == tenant_id, UserSession.user_id == user_id)
                .order_by(UserSession.issued_at.desc())
            )
            .scalars()
            .all()
        )

    def revoke_session(
        self,
        session: Session,
        *,
        session_id: UUID,
        tenant_id: UUID,
        user_id: UUID,
    ) -> UserSession:
        """Revoke a specific session belonging to the authenticated user & tenant."""
        target = session.execute(
            select(UserSession).where(
                UserSession.id == session_id,
                UserSession.tenant_id == tenant_id,
                UserSession.user_id == user_id,
            )
        ).scalar_one_or_none()
        if target is None:
            raise SessionNotFoundError("Session not found")

        now = datetime.now(UTC)
        self._revoke_token_family(
            session,
            token_family_id=target.token_family_id,
            reason="user_session_revoked",
            now=now,
        )
        session.refresh(target)
        return target
