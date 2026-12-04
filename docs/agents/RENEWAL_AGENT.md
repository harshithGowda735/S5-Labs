# Renewal Intelligence Agent (`renewal_agent`)

## 1. Responsibility
Tracks upcoming contract renewals, evaluates notice deadlines, synthesizes usage and spend signals into renewal decision briefs, and drafts non-renewal notices when requested.

## 2. Input & Output Schemas
- **Input**: `RenewalAnalysisInput(tenant_id, contract_id, reference_time_utc)`
- **Output (`AgentResult.structured_result`)**: `RenewalAnalysisOutput(expiration_date, notice_deadline_utc, days_remaining, risk_score, recommendation, decision_brief, draft_notice_text?)`
- **Proposed Actions**: May emit `PROPOSE_NON_RENEWAL_NOTICE` or `PROPOSE_RENEWAL_PAYMENT`.

## 3. Allowed Tools
- `fetch_contract_renewal_terms(contract_id)` (read-only)
- `fetch_spend_and_usage_summary(vendor_id)` (read-only)

## 4. Mandatory Restrictions
- **Never** sends legal or non-renewal notices directly; `PROPOSE_NON_RENEWAL_NOTICE` is high-risk and requires `STEP_UP` human approval + Execution Gateway.
- **Never** computes deadlines via LLM; uses deterministic timezone-aware date arithmetic.
