"""Spend CSV validation, duplicate invoice detection, and persistence service."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.spend import SpendImportBatch, SpendRecord
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository

_ALLOWED_PAYMENT_STATUSES = frozenset({"PENDING", "PAID", "OVERDUE", "DISPUTED", "VOID"})
_REQUIRED_COLUMNS = frozenset(
    {"vendor", "invoice_number", "amount", "currency", "invoice_date", "payment_status"}
)
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_INVOICE_NORM_RE = re.compile(r"[^A-Za-z0-9]+")


class SpendServiceError(Exception):
    """Typed domain error for spend import and retrieval."""

    def __init__(self, message: str, *, status_code: int, code: str = "SPEND_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _normalize_invoice_number(raw: str) -> str:
    return _INVOICE_NORM_RE.sub("", raw).upper()


def _parse_amount_minor(raw: str) -> int:
    cleaned = raw.strip().replace(",", "")
    if not cleaned:
        raise ValueError("amount is required")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal amount '{raw}'") from exc
    if not dec.is_finite() or dec < 0:
        raise ValueError("amount must be a finite non-negative number")
    # Reject > 2 decimal places to avoid silent rounding surprises on financial imports.
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("amount cannot have more than 2 decimal places")
    return int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _compute_duplicate_fingerprint(
    *,
    tenant_id: UUID,
    vendor_id: UUID,
    invoice_number: str,
    amount_minor: int,
    currency: str,
    invoice_date: date,
) -> str:
    norm_inv = _normalize_invoice_number(invoice_number)
    canonical = (
        f"{tenant_id}|{vendor_id}|{norm_inv}|{amount_minor}|{currency}|{invoice_date.isoformat()}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SpendService:
    """Handles tenant-scoped CSV spend ingestion, validation, and duplicate detection."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._batch_repo = TenantScopedRepository(
            session=session, model=SpendImportBatch, context=context
        )
        self._record_repo = TenantScopedRepository(
            session=session, model=SpendRecord, context=context
        )

    def _resolve_vendor(self, raw_vendor: str) -> Vendor | None:
        cleaned = raw_vendor.strip()
        if not cleaned:
            return None

        # Try UUID match first if caller passed a vendor UUID.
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
    ) -> tuple[SpendImportBatch, list[SpendRecord]]:
        """Validate and import spend CSV rows, flagging potential duplicate invoices."""
        if not csv_bytes:
            raise SpendServiceError("Uploaded CSV file is empty", status_code=422)

        try:
            text = csv_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise SpendServiceError(
                "CSV file must be valid UTF-8",
                status_code=422,
                code="INVALID_CSV_ENCODING",
            ) from exc

        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise SpendServiceError("CSV file is missing a header row", status_code=422)

        normalized_headers = {h.strip().lower(): h for h in reader.fieldnames if h is not None}
        missing = sorted(_REQUIRED_COLUMNS - set(normalized_headers.keys()))
        if missing:
            raise SpendServiceError(
                f"CSV is missing required columns: {', '.join(missing)}",
                status_code=422,
                code="MISSING_CSV_COLUMNS",
            )

        rows = list(reader)
        if not rows:
            raise SpendServiceError("CSV file contains no data rows", status_code=422)

        batch = SpendImportBatch(
            tenant_id=self._context.tenant_id,
            uploaded_by_user_id=self._context.user_id,
            source_filename=filename[:255] or "spend.csv",
            source_type="CSV",
            total_rows=len(rows),
            status="COMPLETED",
        )
        self._batch_repo.add(batch)

        persisted_records: list[SpendRecord] = []
        errors: list[dict[str, Any]] = []
        duplicate_count = 0

        # Track in-batch keys so duplicates within the same CSV are also detected.
        in_batch_by_fp: dict[str, UUID] = {}
        in_batch_by_inv: dict[tuple[UUID, str], UUID] = {}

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

                invoice_number = row_map.get("invoice_number", "")
                if not invoice_number:
                    raise ValueError("invoice_number is required")

                amount_minor = _parse_amount_minor(row_map.get("amount", ""))
                currency = row_map.get("currency", "").upper()
                if not _CURRENCY_RE.match(currency):
                    raise ValueError(f"currency '{currency}' must be a 3-letter ISO code")

                try:
                    invoice_date = date.fromisoformat(row_map.get("invoice_date", ""))
                except ValueError as exc:
                    raise ValueError("invoice_date must be YYYY-MM-DD") from exc

                due_raw = row_map.get("due_date", "")
                due_date: date | None = None
                if due_raw:
                    try:
                        due_date = date.fromisoformat(due_raw)
                    except ValueError as exc:
                        raise ValueError("due_date must be YYYY-MM-DD") from exc
                    if due_date < invoice_date:
                        raise ValueError("due_date cannot be earlier than invoice_date")

                payment_status = row_map.get("payment_status", "").upper()
                if payment_status not in _ALLOWED_PAYMENT_STATUSES:
                    raise ValueError(f"unsupported payment_status '{payment_status}'")

                source_system = row_map.get("source_system", "") or "CSV_IMPORT"

                fingerprint = _compute_duplicate_fingerprint(
                    tenant_id=self._context.tenant_id,
                    vendor_id=vendor.id,
                    invoice_number=invoice_number,
                    amount_minor=amount_minor,
                    currency=currency,
                    invoice_date=invoice_date,
                )
                norm_inv = _normalize_invoice_number(invoice_number)

                dup_of_id = in_batch_by_fp.get(fingerprint) or in_batch_by_inv.get(
                    (vendor.id, norm_inv)
                )
                if dup_of_id is None:
                    existing_dup = self._session.execute(
                        select(SpendRecord.id)
                        .where(
                            SpendRecord.tenant_id == self._context.tenant_id,
                            SpendRecord.vendor_id == vendor.id,
                            (SpendRecord.duplicate_fingerprint == fingerprint)
                            | (
                                func.upper(
                                    func.regexp_replace(
                                        SpendRecord.invoice_number, "[^A-Za-z0-9]+", "", "g"
                                    )
                                )
                                == norm_inv
                            ),
                        )
                        .order_by(SpendRecord.created_at.asc())
                        .limit(1)
                    ).scalar_one_or_none()
                    dup_of_id = existing_dup

                is_dup = dup_of_id is not None
                if is_dup:
                    duplicate_count += 1

                record = SpendRecord(
                    tenant_id=self._context.tenant_id,
                    vendor_id=vendor.id,
                    import_batch_id=batch.id,
                    row_number=idx,
                    vendor_name_raw=vendor_raw[:255],
                    invoice_number=invoice_number[:128],
                    amount_minor=amount_minor,
                    currency=currency,
                    invoice_date=invoice_date,
                    due_date=due_date,
                    payment_status=payment_status,
                    source_system=source_system[:64],
                    duplicate_fingerprint=fingerprint,
                    is_potential_duplicate=is_dup,
                    duplicate_of_record_id=dup_of_id,
                    raw_payload=dict(row_map),
                )
                self._record_repo.add(record)
                persisted_records.append(record)

                in_batch_by_fp.setdefault(fingerprint, record.id)
                in_batch_by_inv.setdefault((vendor.id, norm_inv), record.id)
            except ValueError as row_exc:
                errors.append({"row_number": idx, "error": str(row_exc)})

        batch.imported_rows = len(persisted_records)
        batch.duplicate_rows = duplicate_count
        batch.invalid_rows = len(errors)
        batch.errors_json = errors
        if len(persisted_records) == 0 and errors:
            batch.status = "FAILED"
        elif errors:
            batch.status = "PARTIAL"
        else:
            batch.status = "COMPLETED"

        self._session.commit()
        return batch, persisted_records

    def list_records(
        self,
        *,
        vendor_id: UUID | None = None,
        payment_status: str | None = None,
        is_potential_duplicate: bool | None = None,
        batch_id: UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SpendRecord], int]:
        stmt = select(SpendRecord).where(SpendRecord.tenant_id == self._context.tenant_id)
        if vendor_id is not None:
            stmt = stmt.where(SpendRecord.vendor_id == vendor_id)
        if payment_status is not None:
            stmt = stmt.where(SpendRecord.payment_status == payment_status)
        if is_potential_duplicate is not None:
            stmt = stmt.where(SpendRecord.is_potential_duplicate.is_(is_potential_duplicate))
        if batch_id is not None:
            stmt = stmt.where(SpendRecord.import_batch_id == batch_id)

        all_rows = list(
            self._session.execute(
                stmt.order_by(SpendRecord.invoice_date.desc(), SpendRecord.created_at.desc())
            )
            .scalars()
            .all()
        )
        return all_rows[offset : offset + limit], len(all_rows)

    def get_batch(self, batch_id: UUID) -> SpendImportBatch:
        batch = self._batch_repo.get_by_id(batch_id)
        if batch is None:
            raise SpendServiceError(
                f"Spend import batch '{batch_id}' not found",
                status_code=404,
                code="SPEND_BATCH_NOT_FOUND",
            )
        return batch
