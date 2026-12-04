# Contributing to `audit-ledger`

- **Module Purpose**: Tamper-evident audit logging and end-to-end evidence lineage.
- **Scope & Ownership**: Canonical serialization, `SHA-256` hash chaining, per-tenant sequence locking, chain verification, evidence graph queries.
- **Allowed Changes**: Evidence graph query endpoints, chain verification CLI/API, external anchoring hooks (ADR-008).
- **Out of Scope (Forbidden)**: **Must NOT** expose `UPDATE` or `DELETE` operations on `audit_events`; agents must never rewrite historical events.
- **Input / Output Contracts**: Accepts typed audit event payloads; returns `AuditEvent` with `seq_num`, `prev_hash`, `event_hash`.
- **Dependencies**: Core DB.
- **Database Ownership**: `audit_events` (append-only).
- **Security Requirements**: Per-tenant `SELECT ... FOR UPDATE` serialization on append to prevent chain forks; canonical JSON before hashing; document DBA threat model honestly.
- **Error Handling & Logging**: Chain verification must report exact `seq_num` of first broken link.
- **Testing & Acceptance Criteria**: Concurrent append test (no forks), tamper-detection test (modifying 1 row breaks verification).
- **PR Checklist**: Append-only enforced, canonical hashing tested, tests pass.
- **Example Task**: `P8-001` — Implement `AuditLedgerService` with per-tenant `SHA-256` hash chaining.
