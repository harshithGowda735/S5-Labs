# Contributing to `sla-recovery`

- **Module Purpose**: Contract-specific SLA uptime evaluation and credit claim preparation.
- **Scope & Ownership**: Uptime aggregation, exclusion-window filtering, contract-specific credit formula evaluator, `SLAAgent` claim narrative.
- **Allowed Changes**: Formula evaluator operators, exclusion-window handlers, claim claim-window validators.
- **Out of Scope (Forbidden)**: **Must NOT** hardcode a single universal SLA credit formula or submit claims directly to vendors.
- **Input / Output Contracts**: Reads `sla_events` and compiled `SLA_CREDIT_FORMULA` policy; writes `sla_claims` (`DRAFT`) and emits `ProposedAction`.
- **Dependencies**: `ingestion`, `policy-engine` (read).
- **Database Ownership**: `sla_claims`.
- **Security Requirements**: Claim amounts computed deterministically in minor currency units; claim submission gated by Policy Engine + Execution Gateway.
- **Error Handling & Logging**: Reject evaluation if contract SLA policy is missing (`RETRIEVE_MORE`).
- **Testing & Acceptance Criteria**: Tests with multiple distinct contract credit formulas, exclusion windows, and expired claim windows.
- **PR Checklist**: No hardcoded credit formula, deterministic `Decimal` math, tests pass.
- **Example Task**: `P5-003` — Implement contract-specific SLA credit formula evaluator.
