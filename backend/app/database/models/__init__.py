"""Central SQLAlchemy model registry for Alembic metadata discovery."""

from app.database.base import Base
from app.database.models.agent import Agent
from app.database.models.document import Document, ExtractionJob
from app.database.models.tenant import Tenant
from app.database.models.user import User
from app.database.models.vendor import Vendor

__all__ = ["Agent", "Base", "Document", "ExtractionJob", "Tenant", "User", "Vendor"]
