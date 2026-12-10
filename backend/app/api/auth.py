"""Authentication, session rotation, and tenant-scoped user provisioning endpoints."""

from __future__ import annotations

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, _get_app_settings, get_authenticated_context
from app.core.config import Settings
from app.core.security import PyJWTVerifier, TokenVerificationError
from app.database.models.tenant import Tenant
from app.database.models.user import User
from app.database.session import get_db_session
from app.modules.auth.schemas import (
    LoginRequest,
    LogoutResponse,
    SessionListResponse,
    SessionSummary,
    TokenResponse,
    UserProvisionRequest,
    UserProvisionResponse,
)
from app.modules.auth.service import (
    AccountDisabledError,
    AccountLockedError,
    AuthService,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    LoginRateLimiter,
    RateLimitExceededError,
    RefreshTokenReuseError,
    SessionNotFoundError,
    UserAlreadyExistsError,
    WeakPasswordError,
)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])

REFRESH_COOKIE_NAME = "s5_refresh_token"
CSRF_COOKIE_NAME = "s5_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"

_optional_bearer = HTTPBearer(auto_error=False)
_login_rate_limiter = LoginRateLimiter()


def get_login_rate_limiter() -> LoginRateLimiter:
    """Return the process-wide login rate limiter (overrideable in tests)."""
    return _login_rate_limiter


class AuthenticatedMeResponse(BaseModel):
    """Non-sensitive authenticated caller and tenant summary."""

    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    tenant_name: str
    tenant_slug: str
    subject: str


def _client_ip(request: Request) -> str:
    """Extract best-effort client IP for rate limiting and session metadata."""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _validate_origin_and_csrf(request: Request, settings: Settings) -> None:
    """Enforce Origin allowlist (when present) and double-submit CSRF token for cookie flows."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.CORS_ALLOW_ORIGINS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin is not allowed",
        )

    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get(CSRF_HEADER_NAME)
    if (
        not csrf_cookie
        or not csrf_header
        or not secrets.compare_digest(csrf_cookie, csrf_header)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid CSRF token",
        )


def _set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    settings: Settings,
) -> None:
    """Set HttpOnly refresh token cookie and readable CSRF double-submit cookie."""
    csrf_token = secrets.token_urlsafe(32)
    refresh_path = f"{settings.API_V1_PREFIX.rstrip('/')}/auth"
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_TTL_SECONDS,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path=refresh_path,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=settings.REFRESH_TOKEN_TTL_SECONDS,
        httponly=False,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        path="/",
    )


def _clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Expire refresh and CSRF cookies on logout or invalid session."""
    refresh_path = f"{settings.API_V1_PREFIX.rstrip('/')}/auth"
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=refresh_path,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        httponly=False,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
    )


@auth_router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    rate_limiter: Annotated[LoginRateLimiter, Depends(get_login_rate_limiter)],
) -> TokenResponse:
    """Authenticate email/password and issue an access JWT + HttpOnly refresh cookie."""
    ip = _client_ip(request)
    ip_email_key = f"{ip}:{payload.email}"
    try:
        rate_limiter.check_and_record(
            ip,
            max_attempts=settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS * 2,
            window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
        )
        rate_limiter.check_and_record(
            ip_email_key,
            max_attempts=settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
            window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc

    service = AuthService(settings=settings)
    try:
        result = service.login(
            session,
            email=payload.email,
            password=payload.password,
            tenant_slug=payload.tenant_slug,
            client_ip=ip,
            user_agent=request.headers.get("user-agent"),
        )
    except InvalidCredentialsError as exc:
        session.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except AccountLockedError as exc:
        session.commit()
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=str(exc)) from exc
    except AccountDisabledError as exc:
        session.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    rate_limiter.reset(ip_email_key)
    session.commit()
    _set_auth_cookies(response, refresh_token=result.refresh_token, settings=settings)
    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        session_id=result.session_id,
        user=result.user,
    )


@auth_router.post("/refresh", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def refresh_session(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> TokenResponse:
    """Rotate the HttpOnly refresh cookie and return a fresh short-lived access JWT."""
    _validate_origin_and_csrf(request, settings)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session cookie is missing",
        )

    service = AuthService(settings=settings)
    try:
        result = service.refresh_session(
            session,
            raw_refresh_token=raw_refresh,
            client_ip=_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RefreshTokenReuseError as exc:
        session.commit()
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except InvalidRefreshTokenError as exc:
        session.commit()
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except AccountDisabledError as exc:
        session.commit()
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    session.commit()
    _set_auth_cookies(response, refresh_token=result.refresh_token, settings=settings)
    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        session_id=result.session_id,
        user=result.user,
    )


@auth_router.post("/logout", response_model=LogoutResponse, status_code=status.HTTP_200_OK)
async def logout(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_optional_bearer)] = None,
) -> LogoutResponse:
    """Revoke the current session family and access token JTI, clearing auth cookies."""
    access_jti: str | None = None
    tenant_id: UUID | None = None
    user_id: UUID | None = None

    if (
        credentials is not None
        and credentials.scheme.lower() == "bearer"
        and settings.JWT_SECRET_KEY
    ):
        verifier = PyJWTVerifier(
            secret_key=settings.JWT_SECRET_KEY,
            issuer=settings.JWT_ISSUER,
            audience=settings.JWT_AUDIENCE,
            allowed_algorithms=settings.JWT_ALLOWED_ALGORITHMS,
        )
        try:
            claims = verifier.verify_access_token(credentials.credentials)
            access_jti = claims.jti
            tenant_id = claims.tenant_id
            user_id = claims.sub
        except TokenVerificationError:
            access_jti = None

    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if raw_refresh and access_jti is None:
        _validate_origin_and_csrf(request, settings)

    service = AuthService(settings=settings)
    revoked_session_id = service.logout(
        session,
        raw_refresh_token=raw_refresh,
        access_jti=access_jti,
        tenant_id=tenant_id,
        user_id=user_id,
    )
    session.commit()
    _clear_auth_cookies(response, settings=settings)
    return LogoutResponse(
        revoked=revoked_session_id is not None or access_jti is not None,
        session_id=revoked_session_id,
    )


@auth_router.post(
    "/users",
    response_model=UserProvisionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def provision_tenant_user(
    payload: UserProvisionRequest,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> UserProvisionResponse:
    """Provision a new user strictly inside the caller's authenticated tenant."""
    service = AuthService(settings=settings)
    try:
        user = service.provision_user(
            session,
            tenant_id=context.tenant_id,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
        )
    except WeakPasswordError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except UserAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AccountDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    session.commit()
    return UserProvisionResponse(
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        status=user.status,
    )


@auth_router.get("/sessions", response_model=SessionListResponse, status_code=status.HTTP_200_OK)
async def list_my_sessions(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> SessionListResponse:
    """List sessions belonging to the authenticated user within their tenant."""
    service = AuthService(settings=settings)
    rows = service.list_sessions(
        session,
        tenant_id=context.tenant_id,
        user_id=context.user_id,
    )
    return SessionListResponse(
        sessions=[
            SessionSummary(
                session_id=row.id,
                token_family_id=row.token_family_id,
                status=row.status,
                issued_at=row.issued_at,
                expires_at=row.expires_at,
                revoked_at=row.revoked_at,
                revocation_reason=row.revocation_reason,
                client_ip=row.client_ip,
                user_agent=row.user_agent,
            )
            for row in rows
        ]
    )


@auth_router.delete(
    "/sessions/{session_id}",
    response_model=LogoutResponse,
    status_code=status.HTTP_200_OK,
)
async def revoke_my_session(
    session_id: UUID,
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
) -> LogoutResponse:
    """Revoke one of the authenticated user's sessions."""
    service = AuthService(settings=settings)
    try:
        revoked = service.revoke_session(
            session,
            session_id=session_id,
            tenant_id=context.tenant_id,
            user_id=context.user_id,
        )
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    session.commit()
    return LogoutResponse(revoked=True, session_id=revoked.id)


@auth_router.get("/me", response_model=AuthenticatedMeResponse, status_code=status.HTTP_200_OK)
async def read_authenticated_me(
    context: Annotated[AuthenticatedContext, Depends(get_authenticated_context)],
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthenticatedMeResponse:
    """Return the verified user and tenant resolved from the Bearer JWT."""
    user = session.execute(
        select(User).where(User.id == context.user_id, User.tenant_id == context.tenant_id)
    ).scalar_one_or_none()
    tenant = session.execute(
        select(Tenant).where(Tenant.id == context.tenant_id)
    ).scalar_one_or_none()

    if user is None or tenant is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated context could not be resolved",
        )

    return AuthenticatedMeResponse(
        user_id=user.id,
        tenant_id=tenant.id,
        email=user.email,
        full_name=user.full_name,
        tenant_name=tenant.name,
        tenant_slug=tenant.slug,
        subject=context.subject,
    )
