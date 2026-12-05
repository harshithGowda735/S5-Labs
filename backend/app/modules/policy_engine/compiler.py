"""Deterministic Contract-to-Policy Compiler (zero LLM usage)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.database.models.obligation import ContractObligation

COMPILER_VERSION = "1.0.0"

_INT_RE = re.compile(r"\b(\d+)\b")
_CURRENCY_RE = re.compile(r"\b([A-Z]{3})\b")
_MONEY_RE = re.compile(r"(\d[\d,]*(?:\.\d{1,2})?)")
_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


class PolicyCompilationError(Exception):
    """Typed domain error raised when an obligation cannot be safely compiled."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 422,
        code: str = "POLICY_COMPILATION_ERROR",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True, slots=True)
class CompiledPolicySpec:
    """Deterministic output produced by compiling one VALIDATED ContractObligation."""

    policy_type: str
    parameters_json: dict[str, Any]
    inferred_effective_from: date | None = None
    inferred_effective_until: date | None = None


def _require_positive_int(
    *,
    effective_value: str | None,
    normalized_value: dict[str, Any] | None,
    norm_key: str,
    label: str,
) -> int:
    if normalized_value is not None and isinstance(normalized_value.get(norm_key), int):
        val = int(normalized_value[norm_key])
        if val > 0:
            return val
    if effective_value:
        match = _INT_RE.search(effective_value.replace(",", ""))
        if match:
            val = int(match.group(1))
            if val > 0:
                return val
    raise PolicyCompilationError(
        f"Cannot compile {label}: missing or non-positive integer quantity.",
        code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
    )


def _parse_money(
    *, effective_value: str | None, normalized_value: dict[str, Any] | None
) -> tuple[int, str]:
    if normalized_value is not None:
        raw_minor = normalized_value.get("amount_minor")
        raw_curr = normalized_value.get("currency")
        if (
            isinstance(raw_minor, int)
            and raw_minor >= 0
            and isinstance(raw_curr, str)
            and len(raw_curr) == 3
        ):
            return raw_minor, raw_curr.upper()

    if not effective_value:
        raise PolicyCompilationError(
            "Cannot compile monetary obligation without a validated value.",
            code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
        )

    money_match = _MONEY_RE.search(effective_value)
    if not money_match:
        raise PolicyCompilationError(
            "Cannot compile monetary obligation: no numeric amount found.",
            code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
        )
    try:
        dec = Decimal(money_match.group(1).replace(",", ""))
    except InvalidOperation as exc:
        raise PolicyCompilationError(
            "Cannot compile monetary obligation: invalid decimal amount.",
            code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
        ) from exc
    if not dec.is_finite() or dec < 0:
        raise PolicyCompilationError(
            "Cannot compile monetary obligation: negative or non-finite amount.",
            code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
        )
    curr_match = _CURRENCY_RE.search(effective_value.upper())
    if not curr_match:
        raise PolicyCompilationError(
            "Cannot compile monetary obligation: 3-letter ISO currency code is required.",
            code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
        )
    amount_minor = int((dec * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return amount_minor, curr_match.group(1)


def _parse_iso_date(
    *, effective_value: str | None, normalized_value: dict[str, Any] | None
) -> date:
    if normalized_value is not None and isinstance(normalized_value.get("date"), str):
        try:
            return date.fromisoformat(normalized_value["date"])
        except ValueError:
            pass
    if effective_value:
        try:
            return date.fromisoformat(effective_value.strip())
        except ValueError as exc:
            raise PolicyCompilationError(
                "Cannot compile date obligation: expected ISO-8601 date (YYYY-MM-DD).",
                code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
            ) from exc
    raise PolicyCompilationError(
        "Cannot compile date obligation: missing date value.",
        code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
    )


def compile_obligation_deterministically(obligation: ContractObligation) -> CompiledPolicySpec:
    """Deterministically compile a single VALIDATED, active ContractObligation."""
    if obligation.validation_status != "VALIDATED" or not obligation.is_active:
        raise PolicyCompilationError(
            "Only active, human-VALIDATED obligations may be compiled into policies.",
            code="UNVALIDATED_SOURCE_OBLIGATION",
        )

    eff_val = (
        obligation.corrected_value
        if obligation.corrected_value is not None
        else obligation.extracted_value
    )
    if eff_val is None or not eff_val.strip():
        raise PolicyCompilationError(
            "Cannot compile obligation with an empty or unresolved effective value.",
            code="AMBIGUOUS_OR_INCOMPLETE_OBLIGATION",
        )
    eff_val = eff_val.strip()
    norm = obligation.normalized_value
    ob_type = obligation.obligation_type

    if ob_type == "MIN_SEAT_COMMITMENT":
        seats = _require_positive_int(
            effective_value=eff_val,
            normalized_value=norm,
            norm_key="seats",
            label="MIN_SEAT_COMMITMENT",
        )
        return CompiledPolicySpec(
            policy_type="SEAT_COMMITMENT_FLOOR",
            parameters_json={"min_seats": seats, "enforce_floor": True},
        )

    if ob_type == "PURCHASED_SEAT_QUANTITY":
        seats = _require_positive_int(
            effective_value=eff_val,
            normalized_value=norm,
            norm_key="seats",
            label="PURCHASED_SEAT_QUANTITY",
        )
        return CompiledPolicySpec(
            policy_type="SEAT_ENTITLEMENT_CAP",
            parameters_json={"purchased_seats": seats},
        )

    if ob_type in {"CONTRACT_VALUE", "PAYMENT_OBLIGATION"}:
        amount_minor, currency = _parse_money(effective_value=eff_val, normalized_value=norm)
        return CompiledPolicySpec(
            policy_type="SPEND_CAP",
            parameters_json={
                "max_amount_minor": amount_minor,
                "currency": currency,
                "source_obligation_type": ob_type,
            },
        )

    if ob_type == "PAYMENT_TERMS":
        net_match = _INT_RE.search(eff_val)
        params: dict[str, Any] = {"terms_text": eff_val}
        if net_match:
            params["net_days"] = int(net_match.group(1))
        return CompiledPolicySpec(policy_type="PAYMENT_TERMS", parameters_json=params)

    if ob_type == "PAYMENT_FREQUENCY":
        upper = eff_val.upper()
        freq = "OTHER"
        for candidate in ("ANNUAL", "QUARTERLY", "MONTHLY", "ONE_TIME"):
            if candidate.replace("_", " ") in upper or candidate in upper:
                freq = candidate
                break
        return CompiledPolicySpec(
            policy_type="PAYMENT_TERMS",
            parameters_json={"billing_frequency": freq, "raw_frequency": eff_val},
        )

    if ob_type == "RENEWAL_NOTICE_PERIOD":
        days = _require_positive_int(
            effective_value=eff_val,
            normalized_value=norm,
            norm_key="days",
            label="RENEWAL_NOTICE_PERIOD",
        )
        return CompiledPolicySpec(
            policy_type="RENEWAL_NOTICE_WINDOW",
            parameters_json={"notice_days": days},
        )

    if ob_type == "RENEWAL_DATE":
        ren_date = _parse_iso_date(effective_value=eff_val, normalized_value=norm)
        return CompiledPolicySpec(
            policy_type="RENEWAL_NOTICE_WINDOW",
            parameters_json={"renewal_date": ren_date.isoformat()},
            inferred_effective_until=ren_date,
        )

    if ob_type == "RENEWAL_CONDITION":
        lower = eff_val.lower()
        auto_renew = "auto" in lower and "no auto" not in lower and "non-auto" not in lower
        return CompiledPolicySpec(
            policy_type="RENEWAL_NOTICE_WINDOW",
            parameters_json={"auto_renew": auto_renew, "condition_text": eff_val},
        )

    if ob_type == "CONTRACT_START_DATE":
        start_d = _parse_iso_date(effective_value=eff_val, normalized_value=norm)
        return CompiledPolicySpec(
            policy_type="CONTRACT_TERM",
            parameters_json={"start_date": start_d.isoformat()},
            inferred_effective_from=start_d,
        )

    if ob_type == "CONTRACT_END_DATE":
        end_d = _parse_iso_date(effective_value=eff_val, normalized_value=norm)
        return CompiledPolicySpec(
            policy_type="CONTRACT_TERM",
            parameters_json={"end_date": end_d.isoformat()},
            inferred_effective_until=end_d,
        )

    if ob_type == "TERMINATION_CONDITION":
        days_match = _INT_RE.search(eff_val)
        term_params: dict[str, Any] = {"condition_text": eff_val}
        if days_match:
            term_params["termination_notice_days"] = int(days_match.group(1))
        return CompiledPolicySpec(policy_type="TERMINATION_GUARD", parameters_json=term_params)

    if ob_type == "SLA_COMMITMENT":
        pct_match = _PCT_RE.search(eff_val)
        sla_params: dict[str, Any] = {"sla_text": eff_val}
        if pct_match:
            sla_params["uptime_threshold_pct"] = pct_match.group(1)
        return CompiledPolicySpec(policy_type="SLA_THRESHOLD", parameters_json=sla_params)

    raise PolicyCompilationError(
        f"Obligation type '{ob_type}' is not supported for deterministic policy compilation.",
        code="UNSUPPORTED_OBLIGATION_TYPE",
    )
