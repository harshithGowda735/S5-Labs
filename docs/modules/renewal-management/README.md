# Renewal Management Module (`renewal-management`)

## Purpose
Monitors contract expiration and non-renewal notice deadlines, scores renewal risk using spend and usage signals, and prepares renewal briefs and draft notices.

## Public Interfaces (Planned)
- `evaluate_upcoming_renewals(tenant_id, horizon_days) -> list[RenewalAlert]`
- `prepare_renewal_brief(tenant_id, contract_id) -> RenewalBrief`

## Database Ownership
Reads `contracts`, `obligations`, `policies`; persists workflow state via `workflows`.
