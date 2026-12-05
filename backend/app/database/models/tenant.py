"""Tenant ORM model representing an isolated customer organization."""

from typing import TYPE_CHECKING

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.database.models.agent import Agent
    from app.database.models.user import User
    from app.database.models.vendor import Vendor


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Top-level organization boundary for multi-tenant isolation."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ACTIVE")

    # passive_deletes=True defers deletion enforcement to PostgreSQL RESTRICT FKs
    # so deleting a tenant cannot silently cascade into business records.
    users: Mapped[list["User"]] = relationship(
        back_populates="tenant",
        passive_deletes=True,
    )
    vendors: Mapped[list["Vendor"]] = relationship(
        back_populates="tenant",
        passive_deletes=True,
    )
    agents: Mapped[list["Agent"]] = relationship(
        back_populates="tenant",
        passive_deletes=True,
    )
