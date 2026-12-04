# S5 Algorithms & Engineering Logic

This document specifies the 15 core algorithms in S5. Probabilistic AI steps are strictly separated from deterministic algorithms.

---

## 1. Contract Clause Extraction & Evidence Mapping *(Hybrid: Deterministic Segmentation + AI Extraction)*
- **Problem**: Extract structured clauses from raw PDFs with verifiable page/offset anchors.
- **Input**: PDF bytes (`ContractDocument`).
- **Output**: List of `ContractClause(clause_type, page_number, char_start, char_end, excerpt, confidence)`.
- **Steps**: (1) PyMuPDF extracts per-page text blocks deterministically. (2) Sectionizer splits into candidate chunks with `(page, offset)`. (3) LLM extracts typed JSON obligations referencing chunk IDs. (4) Deterministic verifier confirms `excerpt` is a substring of the cited page.
- **Complexity**: $O(P)$ page extraction + $O(C)$ chunk calls.
- **Edge Cases**: Scanned/image-only PDFs (flag `NEEDS_OCR` / `INSUFFICIENT_EVIDENCE`), multi-page clauses.

## 2. Contract-to-Policy Compilation *(Deterministic)*
- **Problem**: Convert validated `Obligation` into an executable `PolicyVersion`.
- **Input**: Validated `Obligation` (`validation_status == APPROVED`).
- **Output**: `PolicyVersion` JSON rule.
- **Steps**: Validate schema against policy template (`MINIMUM_SEAT_COMMITMENT`, `RENEWAL_NOTICE_WINDOW`, `PAYMENT_CAP`, `SLA_CREDIT_FORMULA`) -> increment `version_num` -> bind `source_obligation_id` -> set `ACTIVE` (superseding prior active version atomically).
- **Edge Cases**: Unvalidated obligation -> reject compilation (`400`).

## 3. Renewal Deadline Calculation *(Deterministic)*
- **Problem**: Compute exact non-renewal notice deadline in the contract's governing timezone.
- **Input**: `expiration_date`, `notice_period_days`, `timezone` (IANA), `business_days_only (bool)`.
- **Output**: `notice_deadline_utc`, `days_remaining`, `urgency_tier`.
- **Pseudocode**:
  ```python
  local_exp = datetime.combine(expiration_date, time(23, 59, 59), ZoneInfo(tz))
  deadline = subtract_business_days(local_exp, notice_period_days) if business_days_only else local_exp - timedelta(days=notice_period_days)
  return deadline.astimezone(timezone.utc)
  ```
- **Edge Cases**: DST transitions, leap years, weekend/holiday notice deadlines.

## 4. Seat Utilization Reconciliation *(Deterministic)*
- **Problem**: Classify seats into `purchased`, `assigned`, `active`, `dormant`, `committed_min`, `safely_removable`.
- **Input**: `Subscription`, `list[License]`, `list[UsageEvent]`, `dormancy_window_days` (e.g., 30).
- **Output**: `SeatReconciliationSummary`.
- **Steps**: Filter `UsageEvent` within `[now - dormancy_window, now]` -> mark assigned licenses with 0 events as `dormant` -> compute counts.
- **Complexity**: $O(L + E)$ using hash sets of active `user_email`.

## 5. Minimum Seat Commitment Enforcement *(Deterministic)*
- **Problem**: Prevent recommending or executing seat reductions below contractual floor.
- **Input**: `purchased_seats`, `active_seats`, `committed_min_seats`.
- **Output**: `target_seats`, `safely_removable_seats`.
- **Pseudocode**:
  ```python
  floor = max(active_seats, committed_min_seats)
  safely_removable = max(0, purchased_seats - floor)
  ```
- **Example**: `purchased=25, active=16, committed_min=20` -> `floor=20`, `safely_removable=5` (never recommends going below 20).

## 6. Invoice Matching & Duplicate Detection *(Deterministic)*
- **Problem**: Match incoming invoice to contract and prevent duplicate payment.
- **Input**: `Invoice(vendor_id, invoice_number, amount_minor, currency, invoice_date)`.
- **Output**: `MatchResult(status, duplicate_of_id?)`.
- **Steps**: Compute `fingerprint = SHA256(f"{vendor_id}|{normalize(invoice_number)}|{amount_minor}|{currency}|{invoice_date}")`. Check unique index `(tenant_id, vendor_id, fingerprint)`. Compare `amount_minor` against contracted schedule/cap.

## 7. Spending Anomaly Detection *(Deterministic Statistics + AI Summary)*
- **Problem**: Flag unusual vendor spend spikes.
- **Input**: Historical monthly spend series $S = [s_1, \dots, s_n]$ and current spend $s_{curr}$.
- **Output**: `AnomalyResult(is_anomaly, z_score, pct_delta)`.
- **Steps**: Compute rolling mean $\mu$ and std $\sigma$ (require $n \ge 3$). Flag if $z = (s_{curr} - \mu)/\sigma > 2.5$ or $s_{curr} > 1.25 \times \text{contract\_cap}$.

## 8. SLA Uptime Calculation *(Deterministic)*
- **Problem**: Compute monthly uptime percentage excluding scheduled maintenance.
- **Input**: `period_start`, `period_end`, `list[SLAEvent]`.
- **Output**: `uptime_pct` (`Decimal`, 4 decimal places).
- **Formula**:
  $$\text{uptime\_pct} = \left(1 - \frac{\sum \text{non\_excluded\_downtime\_seconds}}{\text{total\_period\_seconds} - \sum \text{excluded\_seconds}}\right) \times 100$$

## 9. Contract-Specific SLA Credit Calculation *(Deterministic)*
- **Problem**: Compute eligible credit using the *specific* contract's tiered/linear formula.
- **Input**: `uptime_pct`, `monthly_fee_minor`, `SLACreditPolicy(tiers: list[Tier], max_credit_pct)`.
- **Output**: `eligible_credit_minor`.
- **Steps**: Sort tiers by `threshold_pct` ascending -> find matching tier where `uptime_pct < tier.threshold_pct` -> `credit = min(monthly_fee_minor * tier.credit_pct, monthly_fee_minor * max_credit_pct)` using integer/Decimal rounding (`ROUND_HALF_UP`).

## 10. Risk-Based Policy Evaluation *(Deterministic)*
- **Problem**: Evaluate `ProposedAction` against active policies in strict precedence order.
- **Evaluation Order**:
  1. Tenant & Agent identity valid? (Else `BLOCK`)
  2. Hard contract/policy constraint violated (e.g., seat < min, duplicate invoice)? (If yes -> `BLOCK`, non-overridable)
  3. Required evidence present & validated? (If missing -> `RETRIEVE_MORE`)
  4. Risk tier >= threshold OR budget/amount requires human sign-off? (If yes -> `STEP_UP`)
  5. All checks pass -> `ALLOW`.

## 11. Canonical Payload Hashing *(Deterministic)*
- **Problem**: Produce a stable `SHA-256` digest of an action payload.
- **Pseudocode**:
  ```python
  canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
  return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
  ```

## 12. Single-Use Token Redemption *(Deterministic + Atomic DB)*
- **Problem**: Prevent token reuse or race-condition double-spend.
- **Steps**: Verify `Ed25519` signature & `exp` -> execute atomic SQL:
  `UPDATE authorization_tokens SET status='REDEEMED', redeemed_at=NOW() WHERE id=:jti AND tenant_id=:tid AND payload_hash=:phash AND status='ACTIVE' AND expires_at > NOW() RETURNING id;`
  If 0 rows returned -> raise `AuthorizationError` (`403`).

## 13. Idempotent Execution *(Deterministic)*
- **Problem**: Ensure retries with the same `Idempotency-Key` do not execute external side effects twice.
- **Steps**: `INSERT INTO idempotency_records (...) ON CONFLICT (tenant_id, scope, key) DO NOTHING`. If conflict: compare `request_hash`; if equal, return stored `response_json`; if different, return `409 Conflict`.

## 14. Audit Hash Chaining *(Deterministic)*
- **Problem**: Detect tampering in `audit_events`.
- **Steps**: Lock tenant ledger head -> `prev_hash = head.event_hash or ("0" * 64)` -> `seq_num = head.seq_num + 1` -> `event_hash = SHA256(f"{tenant_id}|{seq_num}|{actor_id}|{event_type}|{resource_id}|{payload_hash}|{created_at_iso}|{prev_hash}")` -> insert row.
- **Complexity**: $O(1)$ per append; $O(N)$ full-chain verification.

## 15. Independent Action Verification *(Deterministic Read-Back)*
- **Problem**: Prove an executed action actually took effect in the target system.
- **Steps**: Wait brief settlement delay (if configured) -> call adapter's `read_back(external_tx_id)` -> compare `actual_state` against `intended_payload` (amount, recipient, seat count, etc.) -> write `VerificationRecord` (`PROVEN`, `MISMATCH`, or `FAILED`).
