"""FastAPI authentication and authenticated tenant-context dependencies."""

from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import PyJWTVerifier, TokenVerificationError
from app.database.models.auth import RevokedAccessToken
from app.database.models.tenant import Tenant
from app.database.models.user import User
from app.database.session import get_db_session

_bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedContext(BaseModel):
    """Immutable authenticated request context derived from verified JWT + DB state.

    Authentication establishes *who* is calling and *which tenant* they belong to.
    It does NOT grant sensitive financial execution permissions (handled later by
    the Deterministic Policy Engine and Ed25519 Authorization Service).
    """

    model_config = ConfigDict(frozen=True)

    user_id: UUID
    tenant_id: UUID
    subject: str
    token_id: str | None = None


class PermissionChecker(Protocol):
    """Extension point for future RBAC/scope checks (kept separate from auth)."""

    def check(self, context: AuthenticatedContext) -> None:
        """Raise HTTPException(403) if the authenticated context lacks permission."""
        ...


def _get_app_settings(request: Request) -> Settings:
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_authenticated_context(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: Annotated[Settings, Depends(_get_app_settings)],
    session: Annotated[Session, Depends(get_db_session)],
) -> AuthenticatedContext:
    """Validate Bearer JWT and resolve active User and Tenant from PostgreSQL."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized("Missing or invalid Bearer authorization header")

    verifier = PyJWTVerifier(
        secret_key=settings.JWT_SECRET_KEY,
        issuer=settings.JWT_ISSUER,
        audience=settings.JWT_AUDIENCE,
        allowed_algorithms=settings.JWT_ALLOWED_ALGORITHMS,
    )
    try:
        claims = verifier.verify_access_token(credentials.credentials)
    except TokenVerificationError as exc:
        raise _unauthorized(str(exc)) from exc

    revoked = session.execute(
        select(RevokedAccessToken.jti).where(RevokedAccessToken.jti == claims.jti)
    ).scalar_one_or_none()
    if revoked is not None:
        raise _unauthorized("Access token has been revoked")

    user = session.execute(
        select(User).where(User.id == claims.sub, User.tenant_id == claims.tenant_id)
    ).scalar_one_or_none()
    if user is None:
        raise _unauthorized("Authenticated user not found")

    if user.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    tenant = session.execute(
        select(Tenant).where(Tenant.id == claims.tenant_id)
    ).scalar_one_or_none()
    if tenant is None or tenant.status != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant is inactive or unavailable",
        )

    return AuthenticatedContext(
        user_id=user.id,
        tenant_id=tenant.id,
        subject=str(user.id),
        token_id=claims.jti,
    )
