"""Pure deterministic analytics for license and spend reconciliation (zero LLM math)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

_INT_RE = re.compile(r"\b(\d+)\b")
_CURRENCY_RE = re.compile(r"\b([A-Z]{3})\b")
_MONEY_RE = re.compile(r"(\d[\d,]*(?:\.\d{1,2})?)")


@dataclass(frozen=True, slots=True)
class LicenseMetrics:
    """Deterministic seat-floor and safe-reduction calculation output."""

    purchased_seats: int
    assigned_seats: int
    active_users: int
    dormant_users: int
    unassigned_seats: int
    contractual_min_seats: int | None
    effective_seat_floor: int
    potential_seat_reduction: int
    utilization_pct: float


def compute_license_metrics(
    *,
    purchased_seats: int,
    assigned_seats: int,
    active_users: int,
    dormant_users: int,
    contractual_min_seats: int | None,
) -> LicenseMetrics:
    """Compute: safe_reduction = max(0, purchased_seats - max(active_users, min_seats))."""
    min_floor = contractual_min_seats if contractual_min_seats is not None else 0
    effective_floor = max(active_users, min_floor)
    safe_reduction = max(0, purchased_seats - effective_floor)
    unassigned = max(0, purchased_seats - assigned_seats)
    utilization_pct = (
        round((active_users / purchased_seats) * 100.0, 2) if purchased_seats > 0 else 0.0
    )
    return LicenseMetrics(
        purchased_seats=purchased_seats,
        assigned_seats=assigned_seats,
        active_users=active_users,
        dormant_users=dormant_users,
        unassigned_seats=unassigned,
        contractual_min_seats=contractual_min_seats,
        effective_seat_floor=effective_floor,
        potential_seat_reduction=safe_reduction,
        utilization_pct=utilization_pct,
    )


def extract_seat_count(
    *, effective_value: str | None, normalized_value: dict[str, Any] | None
) -> int | None:
    """Parse an integer seat count from normalized_value or validated text."""
    if normalized_value is not None and isinstance(normalized_value.get("seats"), int):
        val = int(normalized_value["seats"])
        return val if val >= 0 else None
    if effective_value:
        match = _INT_RE.search(effective_value.replace(",", ""))
        if match:
            return int(match.group(1))
    return None


def extract_monetary_obligation(
    *, effective_value: str | None, normalized_value: dict[str, Any] | None
) -> tuple[int, str] | None:
    """Parse (amount_minor, currency) from normalized_value or validated text."""
    if normalized_value is not None:
        raw_minor = normalized_value.get("amount_minor")
        raw_curr = normalized_value.get("currency")
        if isinstance(raw_minor, int) and isinstance(raw_curr, str) and len(raw_curr) == 3:
            return raw_minor, raw_curr.upper()

    if not effective_value:
        return None

    curr_match = _CURRENCY_RE.search(effective_value.upper())
    money_match = _MONEY_RE.search(effective_value)
    if not money_match:
        return None
    try:
        dec = Decimal(money_match.group(1).replace(",", ""))
    except InvalidOperation:
        return None
    if not dec.is_finite() or dec < 0:
        return None
    amount_minor = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    currency = curr_match.group(1) if curr_match else "USD"
    return amount_minor, currency


def is_latest_snapshot(
    candidate_date: date,
    candidate_created_at: object,
    current_date: date,
    current_created_at: object,
) -> bool:
    """Compare two snapshots deterministically by (snapshot_date, created_at)."""
    if candidate_date != current_date:
        return candidate_date > current_date
    return str(candidate_created_at) > str(current_created_at)
