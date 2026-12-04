# Contributing to `authorization`

- **Module Purpose**: Cryptographic binding of approvals and scoped single-use execution tokens.
- **Scope & Ownership**: Risk classification, canonical payload hashing (`SHA-256`), `Ed25519` signing/verification, atomic token redemption.
- **Allowed Changes**: Risk tier rules, token claim validation, approval state machine.
- **Out of Scope (Forbidden)**: **Must NOT** trust agent claims without Policy Engine clearance or execute external actions directly.
- **Input / Output Contracts**: Accepts `PolicyDecision` (`ALLOW` or approved `STEP_UP`); outputs signed `Ed25519` token or atomic redemption confirmation.
- **Dependencies**: `policy-engine`, `audit-ledger`, `cryptography`.
- **Database Ownership**: `approvals`, `authorization_tokens`.
- **Security Requirements**: Atomic `UPDATE ... WHERE status='ACTIVE' AND expires_at > NOW()`; reject any payload hash mismatch with `403`; never log raw private keys or signed tokens.
- **Error Handling & Logging**: Emit high-severity security audit events on replay, expiry, or hash-mismatch attempts.
- **Testing & Acceptance Criteria**: Concurrency replay test (two parallel redemptions -> exactly one succeeds), payload-tamper test, expiry test.
- **PR Checklist**: Requires `CODEOWNERS` security review, all tamper/replay tests pass.
- **Example Task**: `P6-003` — Implement `Ed25519` token minting and atomic PostgreSQL single-use redemption.
