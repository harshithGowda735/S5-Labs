# S5 Algorithms & Engineering Logic

This document specifies the 15 core algorithms in S5. Probabilistic AI steps are strictly separated from deterministic algorithms.

---

## 1. Hybrid PDF Extraction, Quality Assessment, Conditional OCR & Evidence Mapping
*(Deterministic PDF/Quality/OCR pipeline + AI-assisted Clause Extraction)*

### 1A. PDF Text Extraction & Page-Level Text Quality Assessment *(Deterministic)*
- **Problem**: Extract text from digital PDFs without unnecessary OCR, while reliably detecting scanned, empty, or garbled pages.
- **Inputs**: `document_id`, `pdf_bytes`, config thresholds (`min_chars`, `max_garbled_ratio`, `min_image_coverage_ratio`).
- **Outputs**: Per-page `PageExtractionDraft(page_number, raw_text, quality_passed, reasons)`.
- **Procedure**: (1) Validate PDF header & check `doc.is_encrypted`. (2) For each page $p \in [1, N]$, extract `raw_text = page.get_text("text")` and image bounding boxes. (3) Check `stripped = raw_text.strip()`, count alphanumeric chars, compute `\ufffd` / control-char ratio, and compute image area coverage ratio. (4) Fail quality if empty, below `min_chars`, `garbled_ratio > max_garbled_ratio`, or (`image_coverage > min_image_coverage_ratio` and sparse text).
- **Pseudocode**:
  ```python
  for page_num, page in enumerate(doc, start=1):
      text = page.get_text("text")
      if is_quality_sufficient(text, page.get_images(full=True), cfg):
          emit_page(page_num, normalize_nfkc(text), method="DIRECT_TEXT", conf=1.0)
      else:
          trigger_ocr_fallback(page_num, page, cfg)
  ```
- **Complexity**: $O(P)$ across $P$ pages.
- **Failure Conditions & Edge Cases**: Corrupted PDF (`CORRUPTED_PDF`), password-protected (`PASSWORD_PROTECTED`), 0-page PDF (`EMPTY_DOCUMENT`), mixed digital+scanned pages, watermark-only pages.
- **Unit Tests**: Text-only PDF skips OCR; mixed PDF runs OCR only on scanned pages; corrupted/encrypted PDFs fail safely.

### 1B. Conditional OCR Fallback *(Deterministic Wrapper over Probabilistic OCR Engine)*
- **Problem**: Recognize text on pages that failed direct text quality assessment without silently returning empty success.
- **Inputs**: PyMuPDF `page`, `render_dpi`, `ocr_timeout_seconds`, `min_ocr_confidence`.
- **Outputs**: `OCRPageResult(text, confidence_score, status, warnings)`.
- **Procedure**: Render page to PNG bytes at `render_dpi` -> invoke `OCREngine.extract_text(image_bytes, timeout)` -> if timeout/exception, mark `FAILED` with error -> if `confidence < min_ocr_confidence`, mark `LOW_CONFIDENCE` with warning -> normalize text and preserve `extraction_method = "OCR"`.
- **Complexity**: $O(W \times H)$ image render + OCR inference per fallback page.
- **Security Considerations**: OCR output is untrusted data (prompt-injection boundary); per-page timeout & max DPI prevent decompression/CPU DoS.
- **Unit Tests**: Scanned PDF triggers OCR; OCR timeout/error produces visible `FAILED` status; low confidence adds warning.

### 1C. Evidence & Page Mapping *(Hybrid: AI Extraction + Deterministic Verification)*
- **Problem**: Anchor every extracted clause and obligation to its exact source document, page number, and extraction method.
- **Inputs**: `list[DocumentPage]`, `ContractAgent` LLM output.
- **Outputs**: `list[ExtractionEvidence(document_id, page_number, extraction_method, excerpt_text, char_start, char_end)]`.
- **Procedure**: LLM extracts typed obligations citing `(page_number, excerpt_text)` -> deterministic verifier checks normalized substring match on that `page_number` -> OCR-derived or unverified obligations are forced to `NEEDS_REVIEW` (never auto-activated).
- **Unit Tests**: Critical clause retains `page_number` and `extraction_method`; fabricated excerpt fails verification.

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

## 11. Payload Canonicalization & SHA-256 Payload Hashing *(Deterministic)*
- **Problem**: Produce an unambiguous, platform-independent `SHA-256` digest of an action payload so any post-approval modification is detected.
- **Inputs**: `payload: dict[str, Any]` (JSON-serializable action payload).
- **Outputs**: `payload_hash: str` (64-char lowercase hex SHA-256 digest).
- **Procedure**: Serialize with sorted keys, no insignificant whitespace, UTF-8 encoding, and compute `SHA-256`.
- **Pseudocode**:
  ```python
  canonical_bytes = json.dumps(
      payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
  ).encode("utf-8")
  payload_hash = hashlib.sha256(canonical_bytes).hexdigest()
  ```
- **Complexity**: $O(N \log N)$ in key count / $O(B)$ in byte length.
- **Failure Conditions & Edge Cases**: Non-JSON types (floats for currency—forbidden; use integer minor units), key reordering (normalized away).
- **Security Considerations**: SHA-256 proves integrity, not signer authenticity (paired with Ed25519 below).
- **Unit Tests**: Equivalent dicts with different key orders yield identical digests; 1-paisa/cent change alters digest.

## 12. Ed25519 Signature Generation & Verification *(Deterministic EdDSA)*
- **Problem**: Authenticate that an Authorization Envelope was issued by S5's Signing Service and has not been tampered with.
- **Inputs (Sign)**: `envelope: AuthorizationEnvelope` (with `key_id`, `payload_hash`, `nonce`, `expires_at`), `ed25519_private_key`.
- **Outputs (Sign)**: `signature_b64: str` (64-byte Ed25519 signature).
- **Inputs (Verify)**: `envelope`, `signature_b64`, `signing_keys` public-key registry.
- **Procedure**:
  1. **Sign**: Canonicalize `envelope` JSON -> sign bytes with `ed25519_private_key.sign(canonical_envelope_bytes)`.
  2. **Verify**: Look up `key_id` in `signing_keys` (`key_status == 'ACTIVE'`, not expired) -> verify `public_key.verify(sig_bytes, canonical_envelope_bytes)` -> check `expires_at > now_utc` -> check `tenant_id`, `agent_id`, `action`, `vendor_id`, `transaction_id`, and `payload_hash == SHA256(canonical(payload))`.
- **Failure Conditions**: Unknown/revoked `key_id`, invalid signature, expired envelope, wrong tenant/agent/action, payload hash mismatch (`403 Forbidden`).
- **Security Considerations**: Ed25519 is a signature scheme, not encryption. Private keys are never exposed to agents, frontend, or ordinary DB tables.
- **Unit Tests**: Valid signature verifies; modified payload, wrong public key, unknown `key_id`, expired envelope, wrong tenant/agent fail.

## 13. Atomic Authorization Redemption & Replay Prevention *(Deterministic + Atomic DB)*
- **Problem**: Guarantee a single-use authorization envelope cannot be redeemed twice under concurrent requests or replay attacks.
- **Inputs**: `authorization_id`, `tenant_id`, `payload_hash`.
- **Outputs**: `RedemptionResult` (success or `403 Forbidden`).
- **Procedure**: Execute a single conditional `UPDATE ... RETURNING` inside PostgreSQL (never `SELECT` then `UPDATE`):
  ```sql
  UPDATE authorization_tokens
  SET status = 'REDEEMED',
      redeemed_at = CURRENT_TIMESTAMP
  WHERE authorization_id = :authorization_id
    AND tenant_id = :tenant_id
    AND payload_hash = :payload_hash
    AND status = 'ISSUED'
    AND expires_at > CURRENT_TIMESTAMP
  RETURNING authorization_id;
  ```
  If 0 rows are returned, reject with `403 Forbidden` and emit a replay/invalid-token audit alert.
- **Complexity**: $O(1)$ indexed row lock in PostgreSQL.
- **Security Considerations**: Prevents TOCTOU race conditions; `nonce` uniqueness provides secondary replay defense.
- **Unit Tests**: Concurrent redemption of the same `authorization_id` yields exactly 1 success and 1 `403`.

## 14. Idempotent Execution *(Deterministic)*
- **Problem**: Ensure retries with the same `Idempotency-Key` do not execute external side effects twice, recognizing DB transactions alone cannot guarantee exactly-once external HTTP calls.
- **Inputs**: `tenant_id`, `scope`, `idempotency_key`, `request_hash`.
- **Outputs**: Cached `ExecutionRecord` or fresh execution slot.
- **Steps**: `INSERT INTO idempotency_records (...) ON CONFLICT (tenant_id, scope, key) DO NOTHING`. If conflict: compare `request_hash`; if equal, return stored `response_json`; if different, return `409 Conflict`. Uncertain external outcomes are reconciled via the Verification Agent.
- **Unit Tests**: Duplicate `Idempotency-Key` returns cached result without re-invoking adapter; different payload with same key returns `409`.

## 15. Audit Hash Chaining *(Deterministic)*
- **Problem**: Detect tampering in `audit_events`.
- **Inputs**: `tenant_id`, `actor_id`, `event_type`, `resource_id`, `payload_hash`.
- **Outputs**: `AuditEvent(seq_num, prev_hash, event_hash)`.
- **Steps**: Lock tenant ledger head -> `prev_hash = head.event_hash or ("0" * 64)` -> `seq_num = head.seq_num + 1` -> `event_hash = SHA256(f"{tenant_id}|{seq_num}|{actor_id}|{event_type}|{resource_id}|{payload_hash}|{created_at_iso}|{prev_hash}")` -> insert row.
- **Complexity**: $O(1)$ per append; $O(N)$ full-chain verification.
- **Security Considerations**: Detects row edits/deletions; external anchoring (ADR-008) planned for privileged-DBA threat.
- **Unit Tests**: Modifying any historical row breaks `verify_tenant_chain`.

## 15. Independent Action Verification *(Deterministic Read-Back)*
- **Problem**: Prove an executed action actually took effect in the target system.
- **Steps**: Wait brief settlement delay (if configured) -> call adapter's `read_back(external_tx_id)` -> compare `actual_state` against `intended_payload` (amount, recipient, seat count, etc.) -> write `VerificationRecord` (`PROVEN`, `MISMATCH`, or `FAILED`).
