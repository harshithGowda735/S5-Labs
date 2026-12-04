# S5 Database Design

## 1. Design Principles

- **Database**: PostgreSQL 16+ (single database for the modular monolith, persisted via Docker named volume `s5_postgres_data`).
- **Primary Keys**: `UUID` (v4 or v7) across all entities.
- **Tenant Isolation**: Every domain table includes `tenant_id UUID NOT NULL REFERENCES tenants(id)` and composite indexes leading with `tenant_id`.
- **Repository Boundary**: All database access is encapsulated behind module-specific repositories or service interfaces. AI agents never receive unrestricted database sessions.
- **Timestamps**: `created_at` and `updated_at` in UTC (`TIMESTAMPTZ`).
- **Migrations**: Managed exclusively via Alembic (`backend/alembic/`). Run `alembic upgrade head` inside the backend container after starting PostgreSQL.
- **MVP Scope Discipline**: Tables are split into **MVP Core** (Phases 1–8) and **Future Extensions** (post-MVP).

---

## 2. MVP Core Entities

| Table | Module Owner | Purpose & Key Columns |
| :--- | :--- | :--- |
| `tenants` | Core | `id (PK)`, `name`, `slug (UNIQUE)`, `status`, `created_at` |
| `users` | Core | `id (PK)`, `tenant_id (FK)`, `email`, `role`, `hashed_password`, `UNIQUE(tenant_id, email)` |
| `agents` | Orchestrator | `id (PK)`, `agent_key (UNIQUE)`, `name`, `allowed_tools (JSONB)`, `is_active` |
| `vendors` | Core | `id (PK)`, `tenant_id (FK)`, `name`, `category`, `external_ref`, `UNIQUE(tenant_id, name)` |
| `contracts` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `title`, `effective_date`, `expiration_date`, `status` |
| `contract_documents` | Ingestion | `id (PK)`, `tenant_id (FK)`, `contract_id (FK)`, `filename`, `sha256_hash`, `storage_path`, `page_count`, `UNIQUE(tenant_id, sha256_hash)` |
| `contract_clauses` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `clause_type`, `page_number`, `excerpt_text`, `confidence` |
| `obligations` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `contract_id (FK)`, `clause_id (FK)`, `obligation_type`, `structured_data (JSONB)`, `validation_status` |
| `policies` | Policy Engine | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `policy_type`, `active_version_id`, `status` |
| `policy_versions` | Policy Engine | `id (PK)`, `tenant_id (FK)`, `policy_id (FK)`, `version_num`, `rules_json (JSONB)`, `source_obligation_id (FK)`, `approved_by`, `UNIQUE(policy_id, version_num)` |
| `invoices` | Spend Intel | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `contract_id (FK)`, `invoice_number`, `amount_minor`, `currency`, `fingerprint`, `UNIQUE(tenant_id, vendor_id, fingerprint)` |
| `payments` | Execution | `id (PK)`, `tenant_id (FK)`, `invoice_id (FK)`, `amount_minor`, `currency`, `status`, `external_tx_id` |
| `subscriptions` | Usage Recon | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `contract_id (FK)`, `purchased_seats`, `committed_min_seats`, `billing_cycle` |
| `licenses` | Usage Recon | `id (PK)`, `tenant_id (FK)`, `subscription_id (FK)`, `user_email`, `assigned_at`, `last_active_at`, `status` |
| `usage_events` | Ingestion | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `user_email`, `event_type`, `occurred_at` |
| `sla_events` | Ingestion | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `incident_start`, `incident_end`, `downtime_seconds`, `is_excluded` |
| `sla_claims` | SLA Recovery | `id (PK)`, `tenant_id (FK)`, `contract_id (FK)`, `period_start`, `period_end`, `eligible_credit_minor`, `status` |
| `workflows` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `workflow_type`, `status`, `correlation_id`, `idempotency_key`, `UNIQUE(tenant_id, idempotency_key)` |
| `agent_tasks` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `workflow_id (FK)`, `agent_id`, `status`, `input_json`, `result_json`, `confidence` |
| `approvals` | Authorization | `id (PK)`, `tenant_id (FK)`, `workflow_id (FK)`, `action_type`, `payload_hash`, `status`, `decided_by`, `decided_at` |
| `authorization_tokens` | Authorization | `id (PK)`, `tenant_id (FK)`, `approval_id (FK)`, `agent_id`, `action_type`, `vendor_id`, `payload_hash`, `status`, `expires_at`, `redeemed_at` |
| `execution_records` | Execution GW | `id (PK)`, `tenant_id (FK)`, `token_id (FK)`, `idempotency_key`, `adapter_name`, `request_hash`, `response_json`, `status`, `UNIQUE(tenant_id, idempotency_key)` |
| `verification_records` | Verification | `id (PK)`, `tenant_id (FK)`, `execution_id (FK)`, `verification_status`, `readback_json`, `verified_at` |
| `audit_events` | Audit Ledger | `id (PK)`, `tenant_id (FK)`, `seq_num`, `actor_id`, `event_type`, `resource_type`, `resource_id`, `payload_hash`, `prev_hash`, `event_hash`, `created_at`, `UNIQUE(tenant_id, seq_num)` |
| `idempotency_records` | Core / GW | `id (PK)`, `tenant_id (FK)`, `scope`, `key`, `request_hash`, `response_json`, `expires_at`, `UNIQUE(tenant_id, scope, key)` |
| `outbox_events` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `event_type`, `payload_json`, `status`, `available_at`, `processed_at` |

---

## 3. Indexing, Transaction Boundaries & Retention

- **Indexing**: Composite `(tenant_id, status)`, `(tenant_id, vendor_id)`, and `(tenant_id, created_at DESC)` on high-volume tables (`invoices`, `usage_events`, `audit_events`, `agent_tasks`).
- **Transaction Boundaries**:
  - Token redemption (`authorization_tokens` `ACTIVE -> REDEEMED`) and `execution_records` creation occur atomically.
  - `audit_events` sequence increment (`seq_num`) uses per-tenant row-level locking (`SELECT ... FOR UPDATE` on tenant ledger head) to guarantee a strict linear hash chain without forks.
- **Retention**: `audit_events`, `execution_records`, `verification_records`, and `policy_versions` are **append-only / immutable** for compliance.

---

## 4. Future Extensions (Post-MVP)
- `pgvector` embedding column on `contract_clauses` (ADR-003).
- Multi-currency FX rate snapshots table.
- External audit anchor receipts table (ADR-008).
