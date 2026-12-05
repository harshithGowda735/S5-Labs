"""Tenant-scoped Vendor CRUD service with duplicate prevention."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository
from app.modules.vendors.schemas import VendorStatus


class VendorServiceError(Exception):
    """Typed domain error for vendor operations."""

    def __init__(self, message: str, *, status_code: int, code: str = "VENDOR_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class VendorService:
    """Handles tenant-scoped vendor creation, retrieval, listing, and updates."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._repo = TenantScopedRepository(session=session, model=Vendor, context=context)

    def create_vendor(
        self,
        *,
        name: str,
        legal_name: str | None = None,
        external_ref: str | None = None,
        category: str | None = None,
        status: VendorStatus = "ACTIVE",
        metadata_json: dict[str, object] | None = None,
    ) -> Vendor:
        cleaned_name = name.strip()
        if not cleaned_name:
            raise VendorServiceError("Vendor name must not be blank", status_code=422)

        cleaned_ref = external_ref.strip() if external_ref and external_ref.strip() else None

        existing = self._session.execute(
            select(Vendor).where(
                Vendor.tenant_id == self._context.tenant_id,
                func.lower(Vendor.name) == cleaned_name.lower(),
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise VendorServiceError(
                f"Vendor '{cleaned_name}' already exists for this tenant",
                status_code=409,
                code="DUPLICATE_VENDOR",
            )

        vendor = Vendor(
            tenant_id=self._context.tenant_id,
            name=cleaned_name,
            legal_name=legal_name.strip() if legal_name and legal_name.strip() else None,
            external_ref=cleaned_ref,
            category=category.strip() if category and category.strip() else None,
            status=status,
            metadata_json=dict(metadata_json) if metadata_json is not None else {},
        )
        try:
            self._repo.add(vendor)
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            raise VendorServiceError(
                "Vendor name or external_ref already exists for this tenant",
                status_code=409,
                code="DUPLICATE_VENDOR",
            ) from exc
        return vendor

    def get_vendor(self, vendor_id: UUID) -> Vendor:
        vendor = self._repo.get_by_id(vendor_id)
        if vendor is None:
            raise VendorServiceError(
                f"Vendor '{vendor_id}' not found",
                status_code=404,
                code="VENDOR_NOT_FOUND",
            )
        return vendor

    def list_vendors(
        self,
        *,
        status: VendorStatus | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Vendor], int]:
        stmt = select(Vendor).where(Vendor.tenant_id == self._context.tenant_id)
        if status is not None:
            stmt = stmt.where(Vendor.status == status)
        if search is not None and search.strip():
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                Vendor.name.ilike(pattern)
                | Vendor.legal_name.ilike(pattern)
                | Vendor.external_ref.ilike(pattern)
            )
        all_rows = list(self._session.execute(stmt.order_by(Vendor.name.asc())).scalars().all())
        total = len(all_rows)
        return all_rows[offset : offset + limit], total

    def update_vendor(
        self,
        vendor_id: UUID,
        *,
        name: str | None = None,
        legal_name: str | None = None,
        external_ref: str | None = None,
        category: str | None = None,
        status: VendorStatus | None = None,
        metadata_json: dict[str, object] | None = None,
    ) -> Vendor:
        vendor = self.get_vendor(vendor_id)

        if name is not None:
            cleaned_name = name.strip()
            if not cleaned_name:
                raise VendorServiceError("Vendor name must not be blank", status_code=422)
            dup = self._session.execute(
                select(Vendor).where(
                    Vendor.tenant_id == self._context.tenant_id,
                    func.lower(Vendor.name) == cleaned_name.lower(),
                    Vendor.id != vendor.id,
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise VendorServiceError(
                    f"Vendor '{cleaned_name}' already exists for this tenant",
                    status_code=409,
                    code="DUPLICATE_VENDOR",
                )
            vendor.name = cleaned_name

        if legal_name is not None:
            vendor.legal_name = legal_name.strip() or None
        if external_ref is not None:
            vendor.external_ref = external_ref.strip() or None
        if category is not None:
            vendor.category = category.strip() or None
        if status is not None:
            vendor.status = status
        if metadata_json is not None:
            vendor.metadata_json = dict(metadata_json)

        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            raise VendorServiceError(
                "Vendor name or external_ref already exists for this tenant",
                status_code=409,
                code="DUPLICATE_VENDOR",
            ) from exc
        return vendor
