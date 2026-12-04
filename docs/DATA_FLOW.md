# S5 Data Flow Specification

This document describes how data moves through S5 from untrusted external ingestion to verified, audited execution.

---

## 1. Trust Zones

S5 enforces four explicit trust zones:

1. **Zone A — Untrusted External Inputs**: Uploaded PDFs, CSVs, ERP payloads, SSO logs, uptime webhooks, and raw LLM responses.
2. **Zone B — Validated Analytical State**: Normalized ingestion records, Pydantic-validated `AgentResult`s, and human-validated `Obligation`s.
3. **Zone C — Deterministic Control Plane**: Compiled `Policy` rules, `PolicyEngine` decisions, `Approval` records, and `AuthorizationToken`s.
4. **Zone D — Controlled Execution & Assurance**: `ExecutionGateway` adapters, `VerificationRecord`s, and the append-only `AuditEvent` ledger.

Data may only cross from Zone A -> Zone B -> Zone C -> Zone D through explicit schema validation, human validation (for policies/approvals), or cryptographic verification.

---

## 2. End-to-End Data Flows

### 2.1 Contract-to-Policy Flow
1. User uploads PDF contract via `/api/v1/contracts/upload`.
2. `ingestion` validates MIME/size, computes `SHA-256`, stores document, and creates `ContractDocument` (`PENDING`).
3. `ContractAgent` extracts candidate `ContractClause`s and `Obligation`s with `(page_number, char_span, confidence)`.
4. Low-confidence or critical obligations enter `NEEDS_REVIEW` in the Approval/Validation Center.
5. Human reviewer validates obligation -> `Contract-to-Policy Compiler` generates `PolicyVersion` (`ACTIVE`).

### 2.2 Telemetry & Reconciliation Flow
1. `ingestion` receives Invoices, ERP spend, SSO activity, License counts, and SLA uptime events.
2. `SpendAgent` & `UsageAgent` run deterministic reconciliation (plus LLM anomaly summarization if needed).
3. If `UsageAgent` detects dormant seats, it checks active `MINIMUM_SEAT_COMMITMENT` policies before proposing a `SEAT_DOWNGRADE` action.

### 2.3 Action Authorization & Execution Flow
1. `Orchestrator` submits `ProposedAction` to `PolicyEngine`.
2. `PolicyEngine` returns `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, or `BLOCK`.
3. On `STEP_UP`, `AuthorizationService` computes `payload_hash = SHA-256(canonical_json(action_payload))` and creates an `Approval` request.
4. Approver signs off on the exact `payload_hash`.
5. `AuthorizationService` mints a short-lived `Ed25519` token containing `(token_id, tenant_id, agent_id, action_type, vendor_id, payload_hash, exp)`.
6. `ExecutionGateway` verifies signature, checks `exp`, atomically marks token `REDEEMED` in PostgreSQL, checks `idempotency_key`, and runs the adapter.
7. `VerificationAgent` independently reads back state from the adapter and writes `VerificationRecord`.
8. Every transition appends a hash-chained `AuditEvent` and links nodes in the Evidence Graph.
