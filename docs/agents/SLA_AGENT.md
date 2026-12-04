# SLA Recovery Agent (`sla_agent`)

## 1. Responsibility
Evaluates vendor uptime and incident telemetry against contract-specific SLA thresholds, exclusion windows, and credit formulas to identify qualifying breaches and prepare vendor credit claims.

## 2. Input & Output Schemas
- **Input**: `SLAAnalysisInput(tenant_id, contract_id, period_start, period_end)`
- **Output (`AgentResult.structured_result`)**: `SLAAnalysisOutput(actual_uptime_pct, threshold_pct, breach_detected, eligible_credit_minor, claim_deadline_utc, claim_narrative)`
- **Proposed Actions**: May emit `PROPOSE_SLA_CLAIM`.

## 3. Allowed Tools
- `fetch_sla_events(vendor_id, period)` (read-only)
- `fetch_contract_sla_policy(contract_id)` (read-only)

## 4. Mandatory Restrictions
- **Never** hardcodes a universal SLA credit formula; must use the validated formula compiled from the specific contract.
- **Never** submits claims externally without Policy Engine + Authorization + Execution Gateway.
