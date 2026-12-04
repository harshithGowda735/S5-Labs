# Contributing to `renewal-management`

- **Module Purpose**: Timezone-aware renewal deadline tracking, risk scoring, and gated notice preparation.
- **Scope & Ownership**: Notice deadline calculation, renewal state machine, `RenewalAgent` brief & notice drafting.
- **Allowed Changes**: Calendar/business-day rules, risk scoring weights, brief templates.
- **Out of Scope (Forbidden)**: **Must NOT** send legal or non-renewal notices directly without Policy Engine + Authorization + Execution Gateway.
- **Input / Output Contracts**: Reads contract dates & spend/usage summaries; emits `RenewalBrief` and `ProposedAction(PROPOSE_NON_RENEWAL_NOTICE)`.
- **Dependencies**: `contract-intelligence`, `spend-intelligence`, `usage-reconciliation`.
- **Database Ownership**: None (read-only on contracts; workflow state owned by Orchestrator).
- **Security Requirements**: All non-renewal notices classified as `HIGH` risk (`STEP_UP` approval required).
- **Error Handling & Logging**: Explicit timezone handling (IANA `ZoneInfo`); fail loudly if contract timezone is missing when business-days-only applies.
- **Testing & Acceptance Criteria**: DST, leap-year, and business-day deadline tests; verified gating of notice dispatch.
- **PR Checklist**: Timezone-aware arithmetic, no direct email/notice dispatch, tests pass.
- **Example Task**: `P5-001` — Implement timezone-aware renewal notice deadline calculator.
