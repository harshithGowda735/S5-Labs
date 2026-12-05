"""Usage CSV validation and historical snapshot persistence service."""

from __future__ import annotations

import csv
import io
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.usage import UsageImportBatch, UsageSnapshot
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository

_REQUIRED_COLUMNS = frozenset(
    {
        "vendor",
        "product",
        "purchased_seats",
        "assigned_seats",
        "active_users",
        "dormant_users",
        "snapshot_date",
    }
)


class UsageServiceError(Exception):
    """Typed domain error for usage import and snapshot retrieval."""

    def __init__(self, message: str, *, status_code: int, code: str = "USAGE_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _parse_non_neg_int(raw: str, field_name: str) -> int:
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError(f"{field_name} is required")
    try:
        val = int(cleaned)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an integer") from exc
    if val < 0:
        raise ValueError(f"{field_name} must be >= 0")
    return val


class UsageService:
    """Handles tenant-scoped CSV usage snapshot ingestion preserving full history."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._batch_repo = TenantScopedRepository(
            session=session, model=UsageImportBatch, context=context
        )
        self._snapshot_repo = TenantScopedRepository(
            session=session, model=UsageSnapshot, context=context
        )

    def _resolve_vendor(self, raw_vendor: str) -> Vendor | None:
        cleaned = raw_vendor.strip()
        if not cleaned:
            return None

        try:
            vendor_uuid = UUID(cleaned)
            by_id = self._session.execute(
                select(Vendor).where(
                    Vendor.tenant_id == self._context.tenant_id,
                    Vendor.id == vendor_uuid,
                )
            ).scalar_one_or_none()
            if by_id is not None:
                return by_id
        except ValueError:
            pass

        by_name = self._session.execute(
            select(Vendor).where(
                Vendor.tenant_id == self._context.tenant_id,
                func.lower(Vendor.name) == cleaned.lower(),
            )
        ).scalar_one_or_none()
        if by_name is not None:
            return by_name

        return self._session.execute(
            select(Vendor).where(
                Vendor.tenant_id == self._context.tenant_id,
                Vendor.external_ref == cleaned,
            )
        ).scalar_one_or_none()

    def import_csv(
        self,
        *,
        filename: str,
        csv_bytes: bytes,
    ) -> tuple[UsageImportBatch, list[UsageSnapshot]]:
        """Validate and append historical usage snapshots from CSV."""
        if not csv_bytes:
            raise UsageServiceError("Uploaded CSV file is empty", status_code=422)

        try:
            text = csv_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UsageServiceError(
                "CSV file must be valid UTF-8",
                status_code=422,
                code="INVALID_CSV_ENCODING",
            ) from exc

        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise UsageServiceError("CSV file is missing a header row", status_code=422)

        normalized_headers = {h.strip().lower(): h for h in reader.fieldnames if h is not None}
        missing = sorted(_REQUIRED_COLUMNS - set(normalized_headers.keys()))
        if missing:
            raise UsageServiceError(
                f"CSV is missing required columns: {', '.join(missing)}",
                status_code=422,
                code="MISSING_CSV_COLUMNS",
            )

        rows = list(reader)
        if not rows:
            raise UsageServiceError("CSV file contains no data rows", status_code=422)

        batch = UsageImportBatch(
            tenant_id=self._context.tenant_id,
            uploaded_by_user_id=self._context.user_id,
            source_filename=filename[:255] or "usage.csv",
            total_rows=len(rows),
            status="COMPLETED",
        )
        self._batch_repo.add(batch)

        persisted_snapshots: list[UsageSnapshot] = []
        errors: list[dict[str, Any]] = []

        for idx, raw_row in enumerate(rows, start=2):
            row_map = {
                k.strip().lower(): (v.strip() if isinstance(v, str) else "")
                for k, v in raw_row.items()
                if k is not None
            }
            try:
                vendor_raw = row_map.get("vendor", "")
                vendor = self._resolve_vendor(vendor_raw)
                if vendor is None:
                    raise ValueError(f"vendor '{vendor_raw}' not found in tenant")

                product_name = row_map.get("product", "")
                if not product_name:
                    raise ValueError("product is required")

                purchased_seats = _parse_non_neg_int(
                    row_map.get("purchased_seats", ""), "purchased_seats"
                )
                assigned_seats = _parse_non_neg_int(
                    row_map.get("assigned_seats", ""), "assigned_seats"
                )
                active_users = _parse_non_neg_int(row_map.get("active_users", ""), "active_users")
                dormant_users = _parse_non_neg_int(
                    row_map.get("dormant_users", ""), "dormant_users"
                )

                if assigned_seats > purchased_seats:
                    raise ValueError(
                        f"assigned_seats ({assigned_seats}) cannot exceed "
                        f"purchased_seats ({purchased_seats})"
                    )
                if active_users + dormant_users > assigned_seats:
                    raise ValueError(
                        f"active_users + dormant_users ({active_users + dormant_users}) "
                        f"cannot exceed assigned_seats ({assigned_seats})"
                    )

                try:
                    snapshot_date = date.fromisoformat(row_map.get("snapshot_date", ""))
                except ValueError as exc:
                    raise ValueError("snapshot_date must be YYYY-MM-DD") from exc

                snapshot = UsageSnapshot(
                    tenant_id=self._context.tenant_id,
                    vendor_id=vendor.id,
                    import_batch_id=batch.id,
                    row_number=idx,
                    product_name=product_name[:255],
                    purchased_seats=purchased_seats,
                    assigned_seats=assigned_seats,
                    active_users=active_users,
                    dormant_users=dormant_users,
                    snapshot_date=snapshot_date,
                    raw_payload=dict(row_map),
                )
                self._snapshot_repo.add(snapshot)
                persisted_snapshots.append(snapshot)
            except ValueError as row_exc:
                errors.append({"row_number": idx, "error": str(row_exc)})

        batch.imported_rows = len(persisted_snapshots)
        batch.invalid_rows = len(errors)
        batch.errors_json = errors
        if len(persisted_snapshots) == 0 and errors:
            batch.status = "FAILED"
        elif errors:
            batch.status = "PARTIAL"
        else:
            batch.status = "COMPLETED"

        self._session.commit()
        return batch, persisted_snapshots

    def list_snapshots(
        self,
        *,
        vendor_id: UUID | None = None,
        product_name: str | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[UsageSnapshot], int]:
        stmt = select(UsageSnapshot).where(UsageSnapshot.tenant_id == self._context.tenant_id)
        if vendor_id is not None:
            stmt = stmt.where(UsageSnapshot.vendor_id == vendor_id)
        if product_name is not None and product_name.strip():
            stmt = stmt.where(UsageSnapshot.product_name.ilike(f"%{product_name.strip()}%"))
        if from_date is not None:
            stmt = stmt.where(UsageSnapshot.snapshot_date >= from_date)
        if to_date is not None:
            stmt = stmt.where(UsageSnapshot.snapshot_date <= to_date)

        all_rows = list(
            self._session.execute(
                stmt.order_by(UsageSnapshot.snapshot_date.desc(), UsageSnapshot.created_at.desc())
            )
            .scalars()
            .all()
        )
        return all_rows[offset : offset + limit], len(all_rows)

    def get_batch(self, batch_id: UUID) -> UsageImportBatch:
        batch = self._batch_repo.get_by_id(batch_id)
        if batch is None:
            raise UsageServiceError(
                f"Usage import batch '{batch_id}' not found",
                status_code=404,
                code="USAGE_BATCH_NOT_FOUND",
            )
        return batch
