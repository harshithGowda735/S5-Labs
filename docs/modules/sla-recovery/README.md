# SLA Recovery Module (`sla-recovery`)

## Purpose
Evaluates vendor uptime and incident telemetry against contract-specific SLA thresholds, exclusion windows, and credit formulas to prepare eligible credit claims.

## Public Interfaces (Planned)
- `evaluate_sla_period(tenant_id, contract_id, period_start, period_end) -> SLAClaimCandidate`

## Database Ownership
`sla_claims`.
