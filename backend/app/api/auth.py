"""Protected authentication context inspection endpoint."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext, get_authenticated_context
from app.database.models.tenant import Tenant
from app.database.models.user import User
from app.database.session import get_db_session

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])


class AuthenticatedMeResponse(BaseModel):
    """Non-sensitive authenticated caller and tenant summary."""

    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    tenant_slug: str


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
        tenant_slug=tenant.slug,
    )
