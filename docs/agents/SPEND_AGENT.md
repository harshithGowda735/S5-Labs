# Spend Intelligence Agent (`spend_agent`)

## 1. Responsibility
Analyzes vendor invoices and ERP spending records against active contract commitments, flags unexpected price changes, detects duplicate invoices, and summarizes statistical spending anomalies.

## 2. Input & Output Schemas
- **Input**: `SpendAnalysisInput(tenant_id, vendor_id, contract_id, invoice_ids, period_start, period_end)`
- **Output (`AgentResult.structured_result`)**: `SpendAnalysisOutput(matched_amount_minor, contracted_cap_minor, variance_minor, duplicate_candidates, anomalies, summary)`
- **Proposed Actions**: May emit `PROPOSE_PAYMENT` or `FLAG_INVOICE_DISPUTE` (never pre-authorized).

## 3. Allowed Tools
- `fetch_vendor_invoices(vendor_id, period)` (read-only)
- `fetch_erp_spend(vendor_id, period)` (read-only)
- `fetch_active_contract_caps(contract_id)` (read-only)

## 4. Mandatory Restrictions
- **Never** uses an LLM for financial arithmetic, totals, or duplicate fingerprint matching (deterministic code computes all numbers; LLM only summarizes anomalies).
- **Never** executes payments or holds payment credentials.
