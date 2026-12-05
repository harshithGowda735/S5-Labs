"""Pure Deterministic Policy Decision Engine (zero LLM usage).

Precedence order (highest wins, hard BLOCK is never overridable):
    BLOCK (4) > RETRIEVE_MORE (3) > STEP_UP (2) > ALLOW (1)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.database.models.policy import PolicyVersion
from app.modules.policy_engine.schemas import PolicyOutcome

_OUTCOME_PRIORITY: dict[PolicyOutcome, int] = {
    "ALLOW": 1,
    "STEP_UP": 2,
    "RETRIEVE_MORE": 3,
    "BLOCK": 4,
}


@dataclass(frozen=True, slots=True)
class EvaluationOutput:
    """Deterministic result produced for a proposed action and active policy versions."""

    outcome: PolicyOutcome
    reason_codes: list[str]
    evaluated_policies: list[dict[str, Any]]
    matched_conditions: list[dict[str, Any]]
    evidence_references: list[dict[str, Any]]


def _pick_higher(current: PolicyOutcome, candidate: PolicyOutcome) -> PolicyOutcome:
    return candidate if _OUTCOME_PRIORITY[candidate] > _OUTCOME_PRIORITY[current] else current


def _is_version_effective(ver: PolicyVersion, eval_date: date) -> bool:
    if ver.effective_from is not None and eval_date < ver.effective_from:
        return False
    if ver.effective_until is not None and eval_date > ver.effective_until:
        return False
    return True


def _build_evidence_ref(ver: PolicyVersion) -> dict[str, Any]:
    return {
        "policy_id": str(ver.policy_id),
        "policy_version_id": str(ver.id),
        "version_num": ver.version_num,
        "source_obligation_id": str(ver.source_obligation_id),
        "source_document_id": str(ver.source_document_id),
        "source_page_number": ver.source_page_number,
        "evidence_text": ver.compilation_metadata.get("evidence_text"),
    }


def _record_policy_eval(
    *,
    ver: PolicyVersion,
    rule_outcome: PolicyOutcome,
    reason_code: str,
    condition: dict[str, Any],
    evaluated_policies: list[dict[str, Any]],
    matched_conditions: list[dict[str, Any]],
    evidence_refs: list[dict[str, Any]],
) -> None:
    evaluated_policies.append(
        {
            "policy_id": str(ver.policy_id),
            "policy_version_id": str(ver.id),
            "version_num": ver.version_num,
            "policy_type": ver.policy_type,
            "rule_outcome": rule_outcome,
            "reason_code": reason_code,
            "source_obligation_id": str(ver.source_obligation_id),
            "source_document_id": str(ver.source_document_id),
            "source_page_number": ver.source_page_number,
        }
    )
    matched_conditions.append(condition)
    evidence_refs.append(_build_evidence_ref(ver))


def evaluate_policies_deterministically(
    *,
    action_type: str,
    vendor_id_present: bool,
    proposed_parameters: dict[str, Any],
    context_data: dict[str, Any],
    active_versions: list[PolicyVersion],
    evaluation_date: date,
) -> EvaluationOutput:
    """Deterministically evaluate a proposed action against active PolicyVersions."""
    # Sort versions deterministically so evaluation order is always identical.
    sorted_versions = sorted(active_versions, key=lambda v: (v.policy_type, str(v.policy_id)))

    evaluated_policies: list[dict[str, Any]] = []
    matched_conditions: list[dict[str, Any]] = []
    evidence_refs: list[dict[str, Any]] = []
    reason_codes: list[str] = []

    def _add_reason(code: str) -> None:
        if code not in reason_codes:
            reason_codes.append(code)

    if not vendor_id_present:
        _add_reason("MISSING_VENDOR_CONTEXT")
        return EvaluationOutput(
            outcome="RETRIEVE_MORE",
            reason_codes=reason_codes,
            evaluated_policies=[],
            matched_conditions=[{"check": "vendor_id", "passed": False}],
            evidence_references=[],
        )

    effective_versions: list[PolicyVersion] = []
    stale_versions_seen = False
    for ver in sorted_versions:
        if _is_version_effective(ver, evaluation_date):
            effective_versions.append(ver)
        else:
            stale_versions_seen = True
            _record_policy_eval(
                ver=ver,
                rule_outcome="RETRIEVE_MORE",
                reason_code="EXPIRED_OR_NOT_YET_EFFECTIVE_POLICY",
                condition={
                    "policy_type": ver.policy_type,
                    "effective_from": ver.effective_from.isoformat()
                    if ver.effective_from
                    else None,
                    "effective_until": (
                        ver.effective_until.isoformat() if ver.effective_until else None
                    ),
                    "evaluation_date": evaluation_date.isoformat(),
                },
                evaluated_policies=evaluated_policies,
                matched_conditions=matched_conditions,
                evidence_refs=evidence_refs,
            )

    if stale_versions_seen and not effective_versions:
        _add_reason("EXPIRED_OR_NOT_YET_EFFECTIVE_POLICY")
        return EvaluationOutput(
            outcome="RETRIEVE_MORE",
            reason_codes=reason_codes,
            evaluated_policies=evaluated_policies,
            matched_conditions=matched_conditions,
            evidence_references=evidence_refs,
        )

    outcome: PolicyOutcome | None = None

    def _apply(candidate: PolicyOutcome, code: str) -> None:
        nonlocal outcome
        _add_reason(code)
        outcome = candidate if outcome is None else _pick_higher(outcome, candidate)

    # ------------------------------------------------------------------
    # 1. SEAT_MODIFICATION
    # ------------------------------------------------------------------
    if action_type == "SEAT_MODIFICATION":
        raw_target = proposed_parameters.get("target_seats")
        if not isinstance(raw_target, int) or isinstance(raw_target, bool) or raw_target < 0:
            _apply("RETRIEVE_MORE", "MISSING_OR_INVALID_TARGET_SEATS")
            return EvaluationOutput(
                outcome=outcome or "RETRIEVE_MORE",
                reason_codes=reason_codes,
                evaluated_policies=evaluated_policies,
                matched_conditions=[{"check": "target_seats", "value": raw_target}],
                evidence_references=evidence_refs,
            )

        floor_policies = [v for v in effective_versions if v.policy_type == "SEAT_COMMITMENT_FLOOR"]
        cap_policies = [v for v in effective_versions if v.policy_type == "SEAT_ENTITLEMENT_CAP"]

        for ver in floor_policies:
            min_seats = ver.parameters_json.get("min_seats")
            if not isinstance(min_seats, int):
                _apply("RETRIEVE_MORE", "INCOMPLETE_SEAT_FLOOR_POLICY")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="RETRIEVE_MORE",
                    reason_code="INCOMPLETE_SEAT_FLOOR_POLICY",
                    condition={"target_seats": raw_target, "min_seats": min_seats},
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
            elif raw_target < min_seats:
                _apply("BLOCK", "BELOW_MIN_SEAT_COMMITMENT")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="BLOCK",
                    reason_code="BELOW_MIN_SEAT_COMMITMENT",
                    condition={"target_seats": raw_target, "min_seats": min_seats, "passed": False},
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
            else:
                _apply("ALLOW", "WITHIN_MIN_SEAT_FLOOR")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="ALLOW",
                    reason_code="WITHIN_MIN_SEAT_FLOOR",
                    condition={"target_seats": raw_target, "min_seats": min_seats, "passed": True},
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )

        for ver in cap_policies:
            purchased = ver.parameters_json.get("purchased_seats")
            if not isinstance(purchased, int):
                _apply("RETRIEVE_MORE", "INCOMPLETE_SEAT_CAP_POLICY")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="RETRIEVE_MORE",
                    reason_code="INCOMPLETE_SEAT_CAP_POLICY",
                    condition={"target_seats": raw_target, "purchased_seats": purchased},
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
            elif raw_target > purchased:
                _apply("STEP_UP", "EXCEEDS_PURCHASED_SEATS")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="STEP_UP",
                    reason_code="EXCEEDS_PURCHASED_SEATS",
                    condition={
                        "target_seats": raw_target,
                        "purchased_seats": purchased,
                        "requires_approval": True,
                    },
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
            else:
                _apply("ALLOW", "WITHIN_PURCHASED_SEATS")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="ALLOW",
                    reason_code="WITHIN_PURCHASED_SEATS",
                    condition={
                        "target_seats": raw_target,
                        "purchased_seats": purchased,
                        "passed": True,
                    },
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )

        if outcome is None:
            _apply("RETRIEVE_MORE", "NO_ACTIVE_SEAT_POLICY")

    # ------------------------------------------------------------------
    # 2. INVOICE_PAYMENT
    # ------------------------------------------------------------------
    elif action_type == "INVOICE_PAYMENT":
        amount_minor = proposed_parameters.get("amount_minor")
        currency = proposed_parameters.get("currency")
        if (
            not isinstance(amount_minor, int)
            or isinstance(amount_minor, bool)
            or amount_minor < 0
            or not isinstance(currency, str)
            or len(currency.strip()) != 3
        ):
            _apply("RETRIEVE_MORE", "MISSING_OR_INVALID_PAYMENT_PARAMETERS")
            return EvaluationOutput(
                outcome=outcome or "RETRIEVE_MORE",
                reason_codes=reason_codes,
                evaluated_policies=evaluated_policies,
                matched_conditions=[{"amount_minor": amount_minor, "currency": currency}],
                evidence_references=evidence_refs,
            )

        norm_curr = currency.strip().upper()
        if context_data.get("is_potential_duplicate") is True:
            _apply("BLOCK", "DUPLICATE_INVOICE_BLOCKED")
            matched_conditions.append({"check": "is_potential_duplicate", "passed": False})

        cum_spend = context_data.get("cumulative_spend_minor", 0)
        if not isinstance(cum_spend, int) or isinstance(cum_spend, bool) or cum_spend < 0:
            _apply("RETRIEVE_MORE", "INVALID_CUMULATIVE_SPEND_CONTEXT")
            cum_spend = 0

        spend_caps = [v for v in effective_versions if v.policy_type == "SPEND_CAP"]
        matched_currency_cap = False
        for ver in spend_caps:
            cap_curr = ver.parameters_json.get("currency")
            cap_minor = ver.parameters_json.get("max_amount_minor")
            if not isinstance(cap_curr, str) or not isinstance(cap_minor, int):
                _apply("RETRIEVE_MORE", "INCOMPLETE_SPEND_CAP_POLICY")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="RETRIEVE_MORE",
                    reason_code="INCOMPLETE_SPEND_CAP_POLICY",
                    condition={"currency": norm_curr, "cap_currency": cap_curr},
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
                continue
            if cap_curr.upper() != norm_curr:
                continue

            matched_currency_cap = True
            projected_total = cum_spend + amount_minor
            if projected_total > cap_minor:
                _apply("BLOCK", "EXCEEDS_SPEND_CAP")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="BLOCK",
                    reason_code="EXCEEDS_SPEND_CAP",
                    condition={
                        "projected_total_minor": projected_total,
                        "max_amount_minor": cap_minor,
                        "currency": norm_curr,
                        "passed": False,
                    },
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
            else:
                _apply("ALLOW", "WITHIN_SPEND_CAP")
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="ALLOW",
                    reason_code="WITHIN_SPEND_CAP",
                    condition={
                        "projected_total_minor": projected_total,
                        "max_amount_minor": cap_minor,
                        "currency": norm_curr,
                        "passed": True,
                    },
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )

        if spend_caps and not matched_currency_cap:
            _apply("RETRIEVE_MORE", "SPEND_CAP_CURRENCY_MISMATCH")
        elif not spend_caps:
            _apply("RETRIEVE_MORE", "NO_ACTIVE_SPEND_CAP_POLICY")

        if context_data.get("requires_step_up") is True:
            _apply("STEP_UP", "CONTEXT_REQUIRES_STEP_UP")

    # ------------------------------------------------------------------
    # 3. RENEWAL_NOTICE
    # ------------------------------------------------------------------
    elif action_type == "RENEWAL_NOTICE":
        raw_notice_date = proposed_parameters.get("notice_date")
        try:
            notice_date = date.fromisoformat(str(raw_notice_date))
        except ValueError:
            _apply("RETRIEVE_MORE", "MISSING_OR_INVALID_RENEWAL_NOTICE_DATE")
            return EvaluationOutput(
                outcome=outcome or "RETRIEVE_MORE",
                reason_codes=reason_codes,
                evaluated_policies=evaluated_policies,
                matched_conditions=[{"notice_date": raw_notice_date}],
                evidence_references=evidence_refs,
            )

        renewal_policies = [
            v for v in effective_versions if v.policy_type == "RENEWAL_NOTICE_WINDOW"
        ]
        term_policies = [v for v in effective_versions if v.policy_type == "CONTRACT_TERM"]

        notice_days: int | None = None
        renewal_date: date | None = None
        for ver in renewal_policies:
            if isinstance(ver.parameters_json.get("notice_days"), int):
                notice_days = int(ver.parameters_json["notice_days"])
            if isinstance(ver.parameters_json.get("renewal_date"), str):
                try:
                    renewal_date = date.fromisoformat(ver.parameters_json["renewal_date"])
                except ValueError:
                    pass
        if renewal_date is None:
            for ver in term_policies:
                if isinstance(ver.parameters_json.get("end_date"), str):
                    try:
                        renewal_date = date.fromisoformat(ver.parameters_json["end_date"])
                    except ValueError:
                        pass

        if not renewal_policies and not term_policies:
            _apply("RETRIEVE_MORE", "NO_ACTIVE_RENEWAL_POLICY")
        elif notice_days is None or renewal_date is None:
            _apply("RETRIEVE_MORE", "INCOMPLETE_RENEWAL_DATES")
            for ver in renewal_policies + term_policies:
                _record_policy_eval(
                    ver=ver,
                    rule_outcome="RETRIEVE_MORE",
                    reason_code="INCOMPLETE_RENEWAL_DATES",
                    condition={"notice_days": notice_days, "renewal_date": str(renewal_date)},
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )
        else:
            deadline = renewal_date - timedelta(days=notice_days)
            if notice_date > deadline:
                _apply("BLOCK", "MISSED_RENEWAL_NOTICE_DEADLINE")
                rule_res: PolicyOutcome = "BLOCK"
                rcode = "MISSED_RENEWAL_NOTICE_DEADLINE"
            else:
                _apply("STEP_UP", "RENEWAL_NOTICE_REQUIRES_APPROVAL")
                rule_res = "STEP_UP"
                rcode = "RENEWAL_NOTICE_REQUIRES_APPROVAL"
            for ver in renewal_policies + term_policies:
                _record_policy_eval(
                    ver=ver,
                    rule_outcome=rule_res,
                    reason_code=rcode,
                    condition={
                        "notice_date": notice_date.isoformat(),
                        "deadline": deadline.isoformat(),
                        "renewal_date": renewal_date.isoformat(),
                        "notice_days": notice_days,
                    },
                    evaluated_policies=evaluated_policies,
                    matched_conditions=matched_conditions,
                    evidence_refs=evidence_refs,
                )

    # ------------------------------------------------------------------
    # 4. TERMINATION_NOTICE
    # ------------------------------------------------------------------
    elif action_type == "TERMINATION_NOTICE":
        raw_notice = proposed_parameters.get("notice_date")
        raw_eff = proposed_parameters.get("effective_termination_date")
        try:
            notice_d = date.fromisoformat(str(raw_notice))
            eff_d = date.fromisoformat(str(raw_eff))
        except ValueError:
            _apply("RETRIEVE_MORE", "MISSING_OR_INVALID_TERMINATION_DATES")
            return EvaluationOutput(
                outcome=outcome or "RETRIEVE_MORE",
                reason_codes=reason_codes,
                evaluated_policies=evaluated_policies,
                matched_conditions=[
                    {"notice_date": raw_notice, "effective_termination_date": raw_eff}
                ],
                evidence_references=evidence_refs,
            )

        term_guards = [v for v in effective_versions if v.policy_type == "TERMINATION_GUARD"]
        if not term_guards:
            _apply("RETRIEVE_MORE", "NO_ACTIVE_TERMINATION_POLICY")
        else:
            lead_days = (eff_d - notice_d).days
            for ver in term_guards:
                req_days = ver.parameters_json.get("termination_notice_days")
                if isinstance(req_days, int) and lead_days < req_days:
                    _apply("BLOCK", "INSUFFICIENT_TERMINATION_NOTICE")
                    _record_policy_eval(
                        ver=ver,
                        rule_outcome="BLOCK",
                        reason_code="INSUFFICIENT_TERMINATION_NOTICE",
                        condition={"lead_days": lead_days, "required_days": req_days},
                        evaluated_policies=evaluated_policies,
                        matched_conditions=matched_conditions,
                        evidence_refs=evidence_refs,
                    )
                else:
                    _apply("STEP_UP", "TERMINATION_REQUIRES_APPROVAL")
                    _record_policy_eval(
                        ver=ver,
                        rule_outcome="STEP_UP",
                        reason_code="TERMINATION_REQUIRES_APPROVAL",
                        condition={"lead_days": lead_days, "required_days": req_days},
                        evaluated_policies=evaluated_policies,
                        matched_conditions=matched_conditions,
                        evidence_refs=evidence_refs,
                    )

    # ------------------------------------------------------------------
    # 5. SLA_CREDIT_CLAIM
    # ------------------------------------------------------------------
    elif action_type == "SLA_CREDIT_CLAIM":
        raw_obs = proposed_parameters.get("observed_uptime_pct")
        try:
            obs_pct = Decimal(str(raw_obs))
            if not obs_pct.is_finite():
                raise InvalidOperation("non-finite")
        except (InvalidOperation, ValueError):
            _apply("RETRIEVE_MORE", "MISSING_OR_INVALID_SLA_OBSERVATION")
            return EvaluationOutput(
                outcome=outcome or "RETRIEVE_MORE",
                reason_codes=reason_codes,
                evaluated_policies=evaluated_policies,
                matched_conditions=[{"observed_uptime_pct": raw_obs}],
                evidence_references=evidence_refs,
            )

        sla_policies = [v for v in effective_versions if v.policy_type == "SLA_THRESHOLD"]
        if not sla_policies:
            _apply("RETRIEVE_MORE", "NO_ACTIVE_SLA_POLICY")
        else:
            for ver in sla_policies:
                raw_thresh = ver.parameters_json.get("uptime_threshold_pct")
                if raw_thresh is None:
                    _apply("RETRIEVE_MORE", "INCOMPLETE_SLA_THRESHOLD")
                    _record_policy_eval(
                        ver=ver,
                        rule_outcome="RETRIEVE_MORE",
                        reason_code="INCOMPLETE_SLA_THRESHOLD",
                        condition={"observed_uptime_pct": str(obs_pct), "threshold": None},
                        evaluated_policies=evaluated_policies,
                        matched_conditions=matched_conditions,
                        evidence_refs=evidence_refs,
                    )
                    continue
                thresh = Decimal(str(raw_thresh))
                if obs_pct >= thresh:
                    _apply("BLOCK", "NO_SLA_BREACH_OBSERVED")
                    _record_policy_eval(
                        ver=ver,
                        rule_outcome="BLOCK",
                        reason_code="NO_SLA_BREACH_OBSERVED",
                        condition={"observed_uptime_pct": str(obs_pct), "threshold": str(thresh)},
                        evaluated_policies=evaluated_policies,
                        matched_conditions=matched_conditions,
                        evidence_refs=evidence_refs,
                    )
                else:
                    _apply("STEP_UP", "SLA_CLAIM_REQUIRES_APPROVAL")
                    _record_policy_eval(
                        ver=ver,
                        rule_outcome="STEP_UP",
                        reason_code="SLA_CLAIM_REQUIRES_APPROVAL",
                        condition={"observed_uptime_pct": str(obs_pct), "threshold": str(thresh)},
                        evaluated_policies=evaluated_policies,
                        matched_conditions=matched_conditions,
                        evidence_refs=evidence_refs,
                    )

    else:
        _apply("RETRIEVE_MORE", "UNSUPPORTED_ACTION_TYPE")

    return EvaluationOutput(
        outcome=outcome or "RETRIEVE_MORE",
        reason_codes=reason_codes,
        evaluated_policies=evaluated_policies,
        matched_conditions=matched_conditions,
        evidence_references=evidence_refs,
    )
