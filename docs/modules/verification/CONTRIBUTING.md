# Contributing to `verification`

- **Module Purpose**: Independent post-execution state verification.
- **Scope & Ownership**: Read-back comparison logic, `VerificationAgent` integration, discrepancy reporting (`PROVEN`, `MISMATCH`, `FAILED`).
- **Allowed Changes**: Adapter read-back comparators, settlement polling windows.
- **Out of Scope (Forbidden)**: **Must NOT** trust `execution_records.status == SUCCEEDED` alone without read-back, and **must NOT** re-execute actions.
- **Input / Output Contracts**: Reads `execution_records` + adapter `read_back(external_tx_id)`; writes `verification_records`.
- **Dependencies**: `execution-gateway` (read-back interface only), `audit-ledger`.
- **Database Ownership**: `verification_records`.
- **Security Requirements**: `tenant_id` scoping; flag any `MISMATCH` as a high-priority alert in `audit-ledger`.
- **Error Handling & Logging**: Distinguish `FAILED` (adapter unreachable) from `MISMATCH` (state differs from intended payload).
- **Testing & Acceptance Criteria**: Tests for `PROVEN`, simulated state `MISMATCH`, and missing external record `FAILED`.
- **PR Checklist**: Independent read-back verified, no mutation side effects, tests pass.
- **Example Task**: `P7-004` — Implement `VerificationService` and `MockAdapter` read-back checks.
