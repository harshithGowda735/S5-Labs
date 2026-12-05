"""Pydantic v2 schemas for deterministic spend, usage, and contract reconciliation."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

FindingSeverity = Literal["INFO", "WARNING", "HIGH"]


class ReconciliationFinding(BaseModel):
    """Deterministic discrepancy or data-quality finding (distinct from confirmed savings)."""

    code: str
    severity: FindingSeverity
    category: Literal["SPEND", "USAGE", "CONTRACT", "VENDOR"]
    message: str
    details: dict[str, Any] = {}


class LicenseReconciliationItem(BaseModel):
    """Deterministic license utilization and safe-reduction calculation for one product."""

    product_name: str
    snapshot_date: date
    purchased_seats: int
    assigned_seats: int
    active_users: int
    dormant_users: int
    unassigned_seats: int
    contractual_min_seats: int | None
    contractual_purchased_seats: int | None
    effective_seat_floor: int
    potential_seat_reduction: int
    utilization_pct: float
    savings_status: Literal["ALIGNED", "DISCREPANCY_DETECTED_UNCONFIRMED"]
    confirmed_savings_minor: int | None = None


class SpendCurrencySummary(BaseModel):
    """Aggregated non-void spend per currency compared against validated contract value."""

    currency: str
    total_spend_minor: int
    invoice_count: int
    duplicate_invoice_count: int
    contractual_value_minor: int | None
    variance_minor: int | None


class VendorReconciliationReport(BaseModel):
    """Full deterministic spend, usage, and validated-contract reconciliation for a vendor."""

    vendor_id: UUID
    vendor_name: str
    vendor_status: str
    contract_authority_status: Literal[
        "VALIDATED_CONTRACTS_PRESENT",
        "UNVALIDATED_ONLY",
        "NO_CONTRACT_OBLIGATIONS",
    ]
    validated_obligations_count: int
    unvalidated_obligations_ignored_count: int
    spend_by_currency: list[SpendCurrencySummary]
    license_reconciliations: list[LicenseReconciliationItem]
    findings: list[ReconciliationFinding]
    generated_at: datetime


class TenantReconciliationSummaryResponse(BaseModel):
    """Tenant-wide deterministic reconciliation summary across all vendors."""

    total_vendors: int
    vendors_with_findings: int
    total_potential_seat_reduction: int
    total_dormant_users: int
    total_duplicate_invoices: int
    reports: list[VendorReconciliationReport]
