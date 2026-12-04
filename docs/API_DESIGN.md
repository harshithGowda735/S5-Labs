# S5 API Design Specification

> **Status:** Proposed REST API contract (`/api/v1`). No endpoints are implemented yet (Phase 0). Implementation begins in Phase 1.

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
| **Health** | `/health` | Liveness & DB readiness | `GET /health/live`, `GET /health/ready` |
| **Contracts** | `/api/v1/contracts` | Upload & inspect contracts | `POST /upload`, `GET /`, `GET /{id}`, `GET /{id}/clauses` |
| **Vendors** | `/api/v1/vendors` | Vendor registry & summaries | `POST /`, `GET /`, `GET /{id}`, `PATCH /{id}` |
| **Obligations** | `/api/v1/obligations` | Review & validate extracted obligations | `GET /`, `POST /{id}/validate`, `POST /{id}/reject` |
| **Policies** | `/api/v1/policies` | Compile, activate, & evaluate policies | `POST /compile`, `GET /`, `POST /{id}/activate`, `POST /evaluate` |
| **Usage** | `/api/v1/usage` | Ingest SSO/license data & seat reconciliation | `POST /ingest`, `GET /reconciliation/{vendor_id}` |
| **Spend** | `/api/v1/spend` | Ingest invoices/ERP & view anomalies | `POST /invoices/ingest`, `GET /anomalies`, `GET /summary` |
| **Renewals** | `/api/v1/renewals` | Upcoming renewals & notice deadlines | `GET /upcoming`, `POST /{contract_id}/prepare-notice` |
| **SLA** | `/api/v1/sla` | Ingest uptime & manage credit claims | `POST /events/ingest`, `GET /claims`, `POST /claims/{id}/prepare` |
| **Agents** | `/api/v1/agents` | Inspect registered agents & task logs | `GET /`, `GET /tasks/{task_id}` |
| **Workflows** | `/api/v1/workflows` | Trigger & monitor orchestrated workflows | `POST /`, `GET /`, `GET /{id}`, `POST /{id}/cancel` |
| **Approvals** | `/api/v1/approvals` | Human-in-the-loop approval queue | `GET /pending`, `POST /{id}/approve`, `POST /{id}/reject` |
| **Authorization** | `/api/v1/authorization` | Scoped Ed25519 token issuance & status | `POST /tokens`, `GET /tokens/{id}` |
| **Executions** | `/api/v1/executions` | Controlled Execution Gateway & read-back | `POST /`, `GET /{id}`, `GET /{id}/verification` |
| **Audit** | `/api/v1/audit` | Hash-chained audit log & evidence graph | `GET /events`, `POST /verify-chain`, `GET /evidence/{resource_id}` |

---

## 3. Example Contract: Approval & Execution

### `POST /api/v1/approvals/{approval_id}/approve`
- **Request**: `{ "payload_hash": "<sha256-hex>", "comment": "Verified against MSA p.12" }`
- **Behavior**: Rejects with `409 Conflict` if `payload_hash` does not match the stored pending action hash.
- **Response (`200 OK`)**: `{ "approval_id": "...", "status": "APPROVED", "decided_at": "..." }`

### `POST /api/v1/executions`
- **Headers**: `Idempotency-Key: <uuid>`
- **Request**: `{ "authorization_token": "<ed25519-jwt-or-jws>", "action_type": "EXECUTE_PAYMENT", "payload": { ... } }`
- **Response (`200 OK` / `202 Accepted`)**: `{ "execution_id": "...", "status": "EXECUTED", "verification_status": "PENDING" }`
- **Error (`403 Forbidden`)**: Invalid signature, expired token, already-redeemed token, or payload hash mismatch.
