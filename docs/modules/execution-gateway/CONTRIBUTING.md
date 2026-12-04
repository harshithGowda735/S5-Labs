# Contributing to `execution-gateway`

- **Module Purpose**: Controlled, idempotent execution of authorized external actions.
- **Scope & Ownership**: Adapter interfaces, MVP mock adapters, idempotency enforcement, token verification delegation.
- **Allowed Changes**: New adapter interfaces, mock adapter implementations, retry-safe error mapping.
- **Out of Scope (Forbidden)**: **Must NOT** execute any request without a valid, freshly redeemed `Ed25519` token from `authorization`; **must NOT** use real payment credentials in MVP.
- **Input / Output Contracts**: Requires `idempotency_key`, `signed_token`, `payload`; returns `ExecutionRecord(execution_id, external_tx_id, status)`.
- **Dependencies**: `authorization` (`redeem_token`), `audit-ledger`.
- **Database Ownership**: `execution_records`, `payments`, `idempotency_records`.
- **Security Requirements**: Reject unauthorized/expired/replayed tokens (`403`); enforce `Idempotency-Key` uniqueness; never treat HTTP 200 as final proof (Verification handles proof).
- **Error Handling & Logging**: Record failed adapter calls in `execution_records` with sanitized error codes.
- **Testing & Acceptance Criteria**: Unauthorized rejection test, idempotency duplicate-key test, mock adapter round-trip tests.
- **PR Checklist**: Token redemption precedes adapter call, `S5_EXECUTION_MODE=mock` respected, tests pass.
- **Example Task**: `P7-001` — Implement `ExecutionGateway` core with `MockPaymentAdapter`.
