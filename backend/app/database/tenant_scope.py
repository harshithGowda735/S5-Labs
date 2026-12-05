"""Reusable application-level tenant-isolation repository base.

All tenant-owned database queries MUST flow through a tenant-scoped repository
bound to an `AuthenticatedContext` derived from a verified JWT and DB state.
Note: This enforces application-level isolation; PostgreSQL Row-Level Security
(RLS) is not enabled in Phase 1.
"""

from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.base import Base


class TenantOwnedModel(Protocol):
    """Structural protocol for ORM models that carry `id` and `tenant_id`."""

    id: object
    tenant_id: object


class TenantScopedRepository[ModelT: Base]:
    """Base repository ensuring every query and mutation is scoped to one tenant."""

    MAX_PAGE_LIMIT = 1000

    def __init__(
        self,
        *,
        session: Session,
        model: type[ModelT],
        context: AuthenticatedContext,
    ) -> None:
        if not hasattr(model, "tenant_id") or not hasattr(model, "id"):
            raise TypeError(f"{model.__name__} must define 'id' and 'tenant_id' columns")
        self._session = session
        self._model = model
        self._tenant_id: UUID = context.tenant_id

    @property
    def tenant_id(self) -> UUID:
        """Return the verified tenant_id for this repository instance."""
        return self._tenant_id

    def get_by_id(self, record_id: UUID) -> ModelT | None:
        """Fetch a single record only if it belongs to the authenticated tenant."""
        stmt = select(self._model).where(
            self._model.id == record_id,  # type: ignore[attr-defined]
            self._model.tenant_id == self._tenant_id,  # type: ignore[attr-defined]
        )
        return self._session.execute(stmt).scalar_one_or_none()

    def list_all(self, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        """List records belonging exclusively to the authenticated tenant."""
        if limit < 1 or limit > self.MAX_PAGE_LIMIT:
            raise ValueError(f"limit must be between 1 and {self.MAX_PAGE_LIMIT}")
        if offset < 0:
            raise ValueError("offset must be >= 0")
        stmt = (
            select(self._model)
            .where(self._model.tenant_id == self._tenant_id)  # type: ignore[attr-defined]
            .limit(limit)
            .offset(offset)
        )
        return list(self._session.execute(stmt).scalars().all())

    def add(self, entity: ModelT) -> ModelT:
        """Persist a new entity, binding its tenant_id to the authenticated context."""
        entity.tenant_id = self._tenant_id  # type: ignore[attr-defined]
        self._session.add(entity)
        self._session.flush()
        return entity

    def update_fields(self, record_id: UUID, **fields: object) -> ModelT | None:
        """Update fields on an owned record; returns None if not owned by this tenant."""
        entity = self.get_by_id(record_id)
        if entity is None:
            return None
        for key, value in fields.items():
            if key in {"id", "tenant_id"}:
                raise ValueError(f"Cannot mutate immutable field '{key}'")
            setattr(entity, key, value)
        self._session.flush()
        return entity
