# Contributing to `usage-reconciliation`

- **Module Purpose**: Deterministic seat utilization classification and safe seat reduction proposals.
- **Scope & Ownership**: Activity-window aggregation, dormancy classification, minimum-seat floor enforcement, `UsageAgent` integration.
- **Allowed Changes**: Dormancy heuristics, SSO/license reconciliation logic, safe reduction proposal builders.
- **Out of Scope (Forbidden)**: **Must NOT** bypass `MINIMUM_SEAT_COMMITMENT` policies or directly call vendor seat-downgrade APIs.
- **Input / Output Contracts**: Reads `usage_events`, `subscriptions`, `licenses`, and active seat policies; outputs `SeatReconciliationSummary` + `ProposedAction`.
- **Dependencies**: `ingestion` (read), `policy-engine` (read active seat floor).
- **Database Ownership**: `subscriptions`, `licenses`.
- **Security Requirements**: `tenant_id` scoping; PII (`user_email`) masked in non-admin logs.
- **Error Handling & Logging**: Handle missing SSO telemetry as `INSUFFICIENT_EVIDENCE`; never assume 0 activity without telemetry window check.
- **Testing & Acceptance Criteria**: Mandatory test: `purchased=25, active=16, committed_min=20 -> safely_removable=5` (never `< 20`).
- **PR Checklist**: Seat floor invariant tested, no direct execution calls, tests pass.
- **Example Task**: `P4-003` — Implement `SeatReconciler` with minimum-seat commitment floor check.
