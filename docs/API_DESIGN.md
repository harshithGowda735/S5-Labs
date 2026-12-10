# S5 API Design Specification

> **Status:** REST API contract (`/api/v1`). Implemented in Phase 1: `GET /health/live`, `GET /health/ready`, and `GET /api/v1/auth/me`. All domain endpoints below remain **proposed** for Phase 2+.

---

## 1. Conventions

- **Base Path**: `/api/v1`
- **Authentication**: Bearer JWT (`Authorization: Bearer <jwt>`) for user/console requests; internal service context for worker calls.
- **Tenant Scoping**: Derived from authenticated JWT claims (`tenant_id`)—never trusted blindly from URL/body alone.
- **Error Format**: RFC 7807 Problem Details (`type`, `title`, `status`, `detail`, `correlation_id`).
- **Idempotency**: Mutating action endpoints (`POST /workflows`, `POST /executions`, `POST /contracts/upload`) accept `Idempotency-Key` header.

---

## 2. Endpoint Groups

| Group | Base Path | Purpose | Key Operations (Proposed) |
| :--- | :--- | :--- | :--- |
| **Health** | `/health` | Liveness & DB readiness *(Implemented)* | `GET /health/live`, `GET /health/ready` |
| **Auth & Sessions** | `/api/v1/auth` | Email/password login, Argon2id credentials, HttpOnly refresh rotation, logout & tenant-scoped user provisioning *(Implemented)* | `POST /login`, `POST /refresh`, `POST /logout`, `POST /users`, `GET /sessions`, `DELETE /sessions/{session_id}`, `GET /me` |
| **Documents** | `/api/v1/documents` | PDF upload, extraction, conditional OCR & page provenance *(Implemented: `POST /`, `GET /`, `GET /{document_id}`, `POST /{document_id}/extract?reprocess_ocr=false` [returns `409 Conflict` when an active processing lease or lock is held; supports stale-lease recovery], `GET /{document_id}/pages`, `GET /{document_id}/extraction-status`)* | `POST /`, `GET /`, `GET /{document_id}`, `POST /{document_id}/extract`, `GET /{document_id}/pages`, `GET /{document_id}/extraction-status` |
| **Contracts** | `/api/v1/contracts` | Upload & inspect contracts | `POST /upload`, `GET /`, `GET /{id}`, `GET /{id}/clauses` |
| **Vendors** | `/api/v1/vendors` | Vendor registry & metadata *(Implemented: `POST /`, `GET /`, `GET /{vendor_id}`, `PATCH /{vendor_id}`)* | `POST /`, `GET /`, `GET /{vendor_id}`, `PATCH /{vendor_id}` |
| **Obligations** | `/api/v1/obligations` | Extract, inspect evidence, & validate contractual obligations *(Implemented: `POST /api/v1/documents/{document_id}/obligations/extract`, `GET /api/v1/documents/{document_id}/obligations`, `GET /api/v1/obligations/{obligation_id}`, `GET /api/v1/obligations/{obligation_id}/evidence`, `PATCH /api/v1/obligations/{obligation_id}/validation`)* | `POST /documents/{id}/obligations/extract`, `GET /documents/{id}/obligations`, `GET /{id}`, `GET /{id}/evidence`, `PATCH /{id}/validation` |
| **Policies** | `/api/v1/policies` | Compile, approve, activate, deactivate, & evaluate versioned policies *(Implemented: `POST /compile/{obligation_id}`, `GET /`, `GET /{policy_id}`, `GET /{policy_id}/versions`, `POST /{policy_id}/versions/{version_id}/approve`, `POST /{policy_id}/versions/{version_id}/activate`, `POST /{policy_id}/versions/{version_id}/reject`, `POST /{policy_id}/deactivate`, `POST /evaluate`, `GET /decisions`, `GET /decisions/{decision_id}`)* | `POST /compile/{obligation_id}`, `POST /evaluate`, `GET /decisions`, `GET /decisions/{decision_id}` |
| **Usage** | `/api/v1/usage` | Import SaaS usage CSV snapshots & history *(Implemented: `POST /import`, `GET /snapshots`, `GET /batches/{batch_id}`)* | `POST /import`, `GET /snapshots`, `GET /batches/{batch_id}` |
| **Spend** | `/api/v1/spend` | Import spend CSVs, detect duplicates & list records *(Implemented: `POST /import`, `GET /records`, `GET /batches/{batch_id}`)* | `POST /import`, `GET /records`, `GET /batches/{batch_id}` |
| **Reconciliation** | `/api/v1/reconciliation` | Deterministic spend/usage/contract reconciliation *(Implemented: `GET /vendors/{vendor_id}`, `GET /summary`)* | `GET /vendors/{vendor_id}`, `GET /summary` |
| **Renewals** | `/api/v1/renewals` | Upcoming renewals & notice deadlines | `GET /upcoming`, `POST /{contract_id}/prepare-notice` |
| **SLA** | `/api/v1/sla` | Ingest uptime & manage credit claims | `POST /events/ingest`, `GET /claims`, `POST /claims/{id}/prepare` |
| **Agents** | `/api/v1/agents` | Inspect registered agents & task logs | `GET /`, `GET /tasks/{task_id}` |
| **Workflows** | `/api/v1/workflows` | Trigger, resume, cancel & inspect LangGraph workflows *(Implemented: `POST /`, `GET /`, `GET /{workflow_id}`, `POST /{workflow_id}/resume`, `POST /{workflow_id}/cancel`)* | `POST /`, `GET /`, `GET /{workflow_id}`, `POST /{workflow_id}/resume`, `POST /{workflow_id}/cancel` |
| **Approvals** | `/api/v1/approvals` | Payload-bound human approval workflow for `STEP_UP` decisions *(Implemented: `POST /`, `GET /`, `GET /{approval_id}`, `POST /{approval_id}/approve`, `POST /{approval_id}/reject`, `POST /{approval_id}/cancel`)* | `POST /`, `GET /`, `GET /{approval_id}`, `POST /{approval_id}/approve`, `POST /{approval_id}/reject`, `POST /{approval_id}/cancel` |
| **Authorizations** | `/api/v1/authorizations` | Ed25519 single-use token issuance, verification & atomic redemption *(Implemented: `POST /tokens`, `POST /tokens/verify`, `POST /tokens/redeem`, `GET /tokens/{authorization_id}`, `GET /keys`)* | `POST /tokens`, `POST /tokens/verify`, `POST /tokens/redeem`, `GET /tokens/{authorization_id}`, `GET /keys` |
| **Executions** | `/api/v1/executions` | Controlled Execution Gateway, verification & reconciliation *(Implemented: `POST /`, `GET /`, `GET /{execution_id}`, `GET /{execution_id}/verification`, `POST /{execution_id}/verify`, `POST /{execution_id}/reconcile`)* | `POST /`, `GET /`, `GET /{execution_id}`, `GET /{execution_id}/verification`, `POST /{execution_id}/verify`, `POST /{execution_id}/reconcile` |
| **Audit** | `/api/v1/audit` | Hash-chained audit log & evidence graph *(Implemented: `GET /events`, `POST /verify-chain`, `GET /evidence/{execution_id}`)* | `GET /events`, `POST /verify-chain`, `GET /evidence/{execution_id}` |

---

## 3. Example Contract: Approval & Execution

### `POST /api/v1/approvals/{approval_id}/approve`
- **Request**: `{ "payload_hash": "<sha256-hex>", "comment": "Verified against MSA p.12" }`
- **Behavior**: Rejects with `409 Conflict` if `payload_hash` does not match the stored pending action hash.
- **Response (`200 OK`)**: `{ "approval_id": "...", "status": "APPROVED", "decided_at": "..." }`

### `POST /api/v1/executions`
- **Headers**: `Idempotency-Key: <uuid>` (required)
- **Request**: `{ "signed_token": "<b64url.b64url>", "actor_id": "...", "action_type": "SEAT_MODIFICATION", "vendor_id": "...", "resource_type": "...", "resource_id": "...", "payload": { ... }, "context_data": { ... } }`
- **Response (`201 Created` / `200 OK` on idempotent replay)**: `{ "id": "...", "status": "PENDING | RUNNING | SUCCEEDED | FAILED | UNKNOWN", "verification_status": "PENDING | PROVEN | VERIFIED | MISMATCH | FAILED | INCONCLUSIVE | UNVERIFIED", ... }`
- **Error (`403 Forbidden` / `409 Conflict` / `422 Unprocessable Content`)**: Invalid Ed25519 signature, expired token, replay, scope/payload/context mismatch (`403`); idempotency conflict or stale policy/approval (`409`); missing `Idempotency-Key` or unsupported `action_type` (`422`).
- **Adapter Isolation**: API routes and business services never invoke execution adapters directly; `ExecutionGatewayService` is the sole caller of `AdapterRegistry`. Uncertain adapter timeouts are recorded as `UNKNOWN` for reconciliation rather than blindly retried.
- **Security Note**: No API endpoint ever returns or accepts private signing keys; `GET /api/v1/authorizations/{authorization_id}` returns envelope metadata and status (`ISSUED | REDEEMED | EXPIRED | REVOKED`) only.
