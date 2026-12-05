"""Deterministic Contract, Spend, and Usage Reconciliation Service."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedContext
from app.database.models.document import Document
from app.database.models.obligation import ContractObligation
from app.database.models.spend import SpendRecord
from app.database.models.usage import UsageSnapshot
from app.database.models.vendor import Vendor
from app.database.tenant_scope import TenantScopedRepository
from app.modules.reconciliation.analytics import (
    compute_license_metrics,
    extract_monetary_obligation,
    extract_seat_count,
)
from app.modules.reconciliation.schemas import (
    LicenseReconciliationItem,
    ReconciliationFinding,
    SpendCurrencySummary,
    TenantReconciliationSummaryResponse,
    VendorReconciliationReport,
)


class ReconciliationServiceError(Exception):
    """Typed domain error for reconciliation operations."""

    def __init__(
        self, message: str, *, status_code: int, code: str = "RECONCILIATION_ERROR"
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class ReconciliationService:
    """Reconciles spend & usage data strictly against VALIDATED contract obligations."""

    def __init__(self, *, session: Session, context: AuthenticatedContext) -> None:
        self._session = session
        self._context = context
        self._vendor_repo = TenantScopedRepository(session=session, model=Vendor, context=context)

    def reconcile_vendor(self, vendor_id: UUID) -> VendorReconciliationReport:
        vendor = self._vendor_repo.get_by_id(vendor_id)
        if vendor is None:
            raise ReconciliationServiceError(
                f"Vendor '{vendor_id}' not found",
                status_code=404,
                code="VENDOR_NOT_FOUND",
            )
        return self._build_vendor_report(vendor)

    def reconcile_all_vendors(self) -> TenantReconciliationSummaryResponse:
        vendors = list(
            self._session.execute(
                select(Vendor)
                .where(Vendor.tenant_id == self._context.tenant_id)
                .order_by(Vendor.name.asc())
            )
            .scalars()
            .all()
        )
        reports = [self._build_vendor_report(v) for v in vendors]
        return TenantReconciliationSummaryResponse(
            total_vendors=len(reports),
            vendors_with_findings=sum(1 for r in reports if r.findings),
            total_potential_seat_reduction=sum(
                item.potential_seat_reduction for r in reports for item in r.license_reconciliations
            ),
            total_dormant_users=sum(
                item.dormant_users for r in reports for item in r.license_reconciliations
            ),
            total_duplicate_invoices=sum(
                s.duplicate_invoice_count for r in reports for s in r.spend_by_currency
            ),
            reports=reports,
        )

    def _build_vendor_report(self, vendor: Vendor) -> VendorReconciliationReport:
        findings: list[ReconciliationFinding] = []

        # 1. Vendor metadata & status checks
        missing_meta: list[str] = []
        if not vendor.legal_name:
            missing_meta.append("legal_name")
        if not vendor.external_ref:
            missing_meta.append("external_ref")
        if missing_meta:
            findings.append(
                ReconciliationFinding(
                    code="MISSING_VENDOR_METADATA",
                    severity="INFO",
                    category="VENDOR",
                    message=f"Vendor is missing metadata fields: {', '.join(missing_meta)}",
                    details={"missing_fields": missing_meta},
                )
            )
        if vendor.status != "ACTIVE":
            findings.append(
                ReconciliationFinding(
                    code="INACTIVE_VENDOR_WITH_ACTIVITY",
                    severity="WARNING",
                    category="VENDOR",
                    message=f"Vendor status is {vendor.status}",
                    details={"status": vendor.status},
                )
            )

        # 2. Load active obligations linked to this vendor's documents.
        # NEVER treat unvalidated obligations as authoritative contractual facts.
        obligations = list(
            self._session.execute(
                select(ContractObligation)
                .join(Document, ContractObligation.document_id == Document.id)
                .where(
                    ContractObligation.tenant_id == self._context.tenant_id,
                    Document.tenant_id == self._context.tenant_id,
                    Document.vendor_id == vendor.id,
                    ContractObligation.is_active.is_(True),
                )
            )
            .scalars()
            .all()
        )
        validated_obs = [o for o in obligations if o.validation_status == "VALIDATED"]
        unvalidated_count = len(obligations) - len(validated_obs)

        if validated_obs:
            contract_status: str = "VALIDATED_CONTRACTS_PRESENT"
        elif unvalidated_count > 0:
            contract_status = "UNVALIDATED_ONLY"
            findings.append(
                ReconciliationFinding(
                    code="UNVALIDATED_CONTRACT_OBLIGATIONS",
                    severity="WARNING",
                    category="CONTRACT",
                    message=(
                        f"Vendor has {unvalidated_count} unvalidated contract obligation(s); "
                        "none are treated as authoritative until human validation."
                    ),
                    details={"unvalidated_count": unvalidated_count},
                )
            )
        else:
            contract_status = "NO_CONTRACT_OBLIGATIONS"
            findings.append(
                ReconciliationFinding(
                    code="MISSING_CONTRACT",
                    severity="INFO",
                    category="CONTRACT",
                    message="No validated contract obligations are linked to this vendor.",
                    details={},
                )
            )

        # Extract authoritative contractual baselines from VALIDATED obligations only.
        contractual_min_seats: int | None = None
        contractual_purchased_seats: int | None = None
        contract_value_by_currency: dict[str, int] = {}

        for ob in validated_obs:
            eff_val = ob.corrected_value if ob.corrected_value is not None else ob.extracted_value
            if ob.obligation_type == "MIN_SEAT_COMMITMENT":
                parsed_seats = extract_seat_count(
                    effective_value=eff_val, normalized_value=ob.normalized_value
                )
                if parsed_seats is not None:
                    contractual_min_seats = (
                        parsed_seats
                        if contractual_min_seats is None
                        else max(contractual_min_seats, parsed_seats)
                    )
            elif ob.obligation_type == "PURCHASED_SEAT_QUANTITY":
                parsed_seats = extract_seat_count(
                    effective_value=eff_val, normalized_value=ob.normalized_value
                )
                if parsed_seats is not None:
                    contractual_purchased_seats = parsed_seats
            elif ob.obligation_type in {"CONTRACT_VALUE", "PAYMENT_OBLIGATION"}:
                parsed_money = extract_monetary_obligation(
                    effective_value=eff_val, normalized_value=ob.normalized_value
                )
                if parsed_money is not None:
                    amt_minor, curr = parsed_money
                    contract_value_by_currency[curr] = (
                        contract_value_by_currency.get(curr, 0) + amt_minor
                    )

        # 3. Spend reconciliation
        spend_records = list(
            self._session.execute(
                select(SpendRecord).where(
                    SpendRecord.tenant_id == self._context.tenant_id,
                    SpendRecord.vendor_id == vendor.id,
                )
            )
            .scalars()
            .all()
        )
        spend_totals: dict[str, int] = defaultdict(int)
        spend_counts: dict[str, int] = defaultdict(int)
        dup_counts: dict[str, int] = defaultdict(int)

        for rec in spend_records:
            if rec.is_potential_duplicate:
                dup_counts[rec.currency] += 1
                findings.append(
                    ReconciliationFinding(
                        code="DUPLICATE_INVOICE",
                        severity="HIGH",
                        category="SPEND",
                        message=(
                            f"Potential duplicate invoice '{rec.invoice_number}' "
                            f"({rec.amount_minor} {rec.currency} minor units)."
                        ),
                        details={
                            "spend_record_id": str(rec.id),
                            "invoice_number": rec.invoice_number,
                            "duplicate_of_record_id": (
                                str(rec.duplicate_of_record_id)
                                if rec.duplicate_of_record_id
                                else None
                            ),
                        },
                    )
                )
            if rec.payment_status != "VOID":
                spend_totals[rec.currency] += rec.amount_minor
                spend_counts[rec.currency] += 1

        all_currencies = sorted(set(spend_totals.keys()) | set(contract_value_by_currency.keys()))
        spend_summaries: list[SpendCurrencySummary] = []
        for curr in all_currencies:
            total_minor = spend_totals.get(curr, 0)
            contract_minor = contract_value_by_currency.get(curr)
            variance = (total_minor - contract_minor) if contract_minor is not None else None
            spend_summaries.append(
                SpendCurrencySummary(
                    currency=curr,
                    total_spend_minor=total_minor,
                    invoice_count=spend_counts.get(curr, 0),
                    duplicate_invoice_count=dup_counts.get(curr, 0),
                    contractual_value_minor=contract_minor,
                    variance_minor=variance,
                )
            )
            if contract_minor is not None and total_minor > contract_minor:
                findings.append(
                    ReconciliationFinding(
                        code="SPEND_EXCEEDS_CONTRACT",
                        severity="HIGH",
                        category="SPEND",
                        message=(
                            f"Total {curr} spend ({total_minor} minor units) exceeds validated "
                            f"contract value ({contract_minor} minor units)."
                        ),
                        details={
                            "currency": curr,
                            "total_spend_minor": total_minor,
                            "contractual_value_minor": contract_minor,
                            "variance_minor": total_minor - contract_minor,
                        },
                    )
                )

        if contract_value_by_currency and spend_totals:
            unmatched_currencies = set(spend_totals.keys()) - set(contract_value_by_currency.keys())
            if unmatched_currencies:
                findings.append(
                    ReconciliationFinding(
                        code="SPEND_CURRENCY_MISMATCH",
                        severity="WARNING",
                        category="SPEND",
                        message=(
                            "Spend recorded in currencies without matching validated contract "
                            f"obligations: {', '.join(sorted(unmatched_currencies))}"
                        ),
                        details={"currencies": sorted(unmatched_currencies)},
                    )
                )

        # 4. Usage & license reconciliation (using latest snapshot per product)
        snapshots = list(
            self._session.execute(
                select(UsageSnapshot)
                .where(
                    UsageSnapshot.tenant_id == self._context.tenant_id,
                    UsageSnapshot.vendor_id == vendor.id,
                )
                .order_by(UsageSnapshot.snapshot_date.desc(), UsageSnapshot.created_at.desc())
            )
            .scalars()
            .all()
        )
        latest_by_product: dict[str, UsageSnapshot] = {}
        for snap in snapshots:
            if snap.product_name not in latest_by_product:
                latest_by_product[snap.product_name] = snap

        license_items: list[LicenseReconciliationItem] = []
        for product_name in sorted(latest_by_product.keys()):
            snap = latest_by_product[product_name]
            metrics = compute_license_metrics(
                purchased_seats=snap.purchased_seats,
                assigned_seats=snap.assigned_seats,
                active_users=snap.active_users,
                dormant_users=snap.dormant_users,
                contractual_min_seats=contractual_min_seats,
            )
            has_discrepancy = metrics.potential_seat_reduction > 0 or snap.dormant_users > 0
            license_items.append(
                LicenseReconciliationItem(
                    product_name=product_name,
                    snapshot_date=snap.snapshot_date,
                    purchased_seats=metrics.purchased_seats,
                    assigned_seats=metrics.assigned_seats,
                    active_users=metrics.active_users,
                    dormant_users=metrics.dormant_users,
                    unassigned_seats=metrics.unassigned_seats,
                    contractual_min_seats=contractual_min_seats,
                    contractual_purchased_seats=contractual_purchased_seats,
                    effective_seat_floor=metrics.effective_seat_floor,
                    potential_seat_reduction=metrics.potential_seat_reduction,
                    utilization_pct=metrics.utilization_pct,
                    savings_status=(
                        "DISCREPANCY_DETECTED_UNCONFIRMED" if has_discrepancy else "ALIGNED"
                    ),
                    confirmed_savings_minor=None,
                )
            )
            if metrics.potential_seat_reduction > 0:
                findings.append(
                    ReconciliationFinding(
                        code="OVER_PURCHASED_SEATS",
                        severity="WARNING",
                        category="USAGE",
                        message=(
                            f"Product '{product_name}': {metrics.potential_seat_reduction} "
                            "excess seat(s) above effective floor "
                            f"({metrics.effective_seat_floor})."
                        ),
                        details={
                            "product_name": product_name,
                            "purchased_seats": metrics.purchased_seats,
                            "active_users": metrics.active_users,
                            "contractual_min_seats": contractual_min_seats,
                            "potential_seat_reduction": metrics.potential_seat_reduction,
                        },
                    )
                )
            if snap.dormant_users > 0:
                findings.append(
                    ReconciliationFinding(
                        code="DORMANT_LICENSES",
                        severity="INFO",
                        category="USAGE",
                        message=(
                            f"Product '{product_name}' has {snap.dormant_users} dormant user(s)."
                        ),
                        details={"product_name": product_name, "dormant_users": snap.dormant_users},
                    )
                )
            if contractual_min_seats is not None and snap.purchased_seats < contractual_min_seats:
                findings.append(
                    ReconciliationFinding(
                        code="PURCHASED_SEATS_BELOW_CONTRACT_MIN",
                        severity="WARNING",
                        category="USAGE",
                        message=(
                            f"Product '{product_name}' purchased seats ({snap.purchased_seats}) "
                            f"is below contractual minimum ({contractual_min_seats})."
                        ),
                        details={
                            "product_name": product_name,
                            "purchased_seats": snap.purchased_seats,
                            "contractual_min_seats": contractual_min_seats,
                        },
                    )
                )

        return VendorReconciliationReport(
            vendor_id=vendor.id,
            vendor_name=vendor.name,
            vendor_status=vendor.status,
            contract_authority_status=contract_status,
            validated_obligations_count=len(validated_obs),
            unvalidated_obligations_ignored_count=unvalidated_count,
            spend_by_currency=spend_summaries,
            license_reconciliations=license_items,
            findings=findings,
            generated_at=datetime.now(UTC),
        )
