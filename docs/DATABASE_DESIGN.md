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
| `users` | Core | `id (PK)`, `tenant_id (FK)`, `email`, `full_name`, `status`, `UNIQUE(tenant_id, email)`, `UNIQUE(tenant_id, id)` |
| `user_credentials` | Auth | `id (PK)`, `tenant_id (FK)`, `user_id (FK, UNIQUE)`, `password_hash` *(Argon2id)*, `password_updated_at`, `failed_login_attempts`, `locked_until`, `FK(tenant_id, user_id)` |
| `user_sessions` | Auth | `id (PK)`, `tenant_id (FK)`, `user_id (FK)`, `token_family_id`, `refresh_token_hash` *(SHA-256, UNIQUE)*, `current_jti`, `status` (`ACTIVE` \| `ROTATED` \| `REVOKED` \| `EXPIRED`), `parent_session_id`, `issued_at`, `expires_at`, `revoked_at`, `revocation_reason`, `client_ip`, `user_agent` |
| `revoked_access_tokens` | Auth | `jti (PK)`, `tenant_id (FK)`, `user_id (FK)`, `expires_at`, `revoked_at` *(access-token JTI denylist)* |
| `agents` | Orchestrator | `id (PK)`, `agent_key (UNIQUE)`, `name`, `allowed_tools (JSONB)`, `is_active` |
| `vendors` | Core | `id (PK)`, `tenant_id (FK)`, `name`, `legal_name`, `external_ref`, `category`, `status`, `metadata_json (JSONB)`, `UNIQUE(tenant_id, name)`, `UNIQUE(tenant_id, external_ref)` |
| `contracts` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `title`, `effective_date`, `expiration_date`, `status` |
| `contract_documents` *(alias: `documents`)* | Ingestion | `id (PK)`, `tenant_id (FK)`, `contract_id (FK)`, `filename`, `sha256_hash`, `storage_path`, `page_count`, `extraction_status`, `processing_lease_id`, `processing_lease_expires_at`, `UNIQUE(tenant_id, sha256_hash)` |
| `document_pages` | Ingestion | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `page_number` (1-based), `extraction_method` (`DIRECT_TEXT` \| `OCR`), `embedded_text`, `ocr_text`, `extracted_text`, `character_count`, `extraction_status`, `quality_status`, `ocr_required`, `confidence_score`, `ocr_metadata (JSONB)`, `warnings (JSONB)`, `processed_at`, `UNIQUE(document_id, page_number)` |
| `extraction_jobs` | Ingestion | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `status`, `ocr_pages_count`, `failed_pages_count`, `started_at`, `completed_at`, `error_message` |
| `extraction_evidence` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `page_id (FK)`, `clause_id (FK)`, `page_number`, `extraction_method`, `char_start`, `char_end`, `bbox_json (JSONB)`, `excerpt_text` |
| `contract_clauses` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `clause_type`, `page_number`, `excerpt_text`, `confidence` |
| `obligations` *(alias: `contract_obligations`)* | Contract Intel | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `document_page_id (FK)`, `extraction_run_id (FK)`, `obligation_type`, `extracted_value`, `corrected_value`, `normalized_value (JSONB)`, `source_attribution`, `page_number`, `evidence_text`, `source_extraction_method`, `confidence_score`, `validation_status`, `validated_by_user_id (FK)`, `validated_at`, `extracted_at`, `warnings (JSONB)` |
| `obligation_extraction_runs` | Contract Intel | `id (PK)`, `tenant_id (FK)`, `document_id (FK)`, `status`, `provider_name`, `model_name`, `input_page_count`, `obligations_count`, `unresolved_fields (JSONB)`, `warnings (JSONB)`, `error_code`, `error_message`, `started_at`, `completed_at` |
| `policies` | Policy Engine | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `policy_type`, `policy_key`, `active_version_id`, `latest_version_num`, `status`, `UNIQUE(tenant_id, policy_key)` |
| `policy_versions` | Policy Engine | `id (PK)`, `tenant_id (FK)`, `policy_id (FK)`, `version_num`, `source_obligation_id (FK)`, `source_document_id (FK)`, `source_page_number`, `vendor_id (FK)`, `policy_type`, `status`, `parameters_json (JSONB)`, `effective_from`, `effective_until`, `compilation_metadata (JSONB)`, `compiled_by_user_id (FK)`, `approved_by_user_id (FK)`, `activated_by_user_id (FK)`, `deactivated_by_user_id (FK)`, `UNIQUE(policy_id, version_num)` |
| `policy_decisions` | Policy Engine | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `actor_id`, `actor_type`, `action_type`, `resource_type`, `resource_id`, `request_payload_json (JSONB)`, `input_digest`, `outcome`, `reason_codes (JSONB)`, `evaluated_policies_json (JSONB)`, `matched_conditions_json (JSONB)`, `evidence_references_json (JSONB)`, `evaluated_at` |
| `spend_import_batches` | Spend Intel | `id (PK)`, `tenant_id (FK)`, `uploaded_by_user_id (FK)`, `source_filename`, `source_type`, `total_rows`, `imported_rows`, `duplicate_rows`, `invalid_rows`, `status`, `errors_json (JSONB)` |
| `spend_records` | Spend Intel | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `import_batch_id (FK)`, `row_number`, `vendor_name_raw`, `invoice_number`, `amount_minor`, `currency`, `invoice_date`, `due_date`, `payment_status`, `source_system`, `duplicate_fingerprint`, `is_potential_duplicate`, `duplicate_of_record_id (FK)`, `raw_payload (JSONB)` |
| `usage_import_batches` | Usage Recon | `id (PK)`, `tenant_id (FK)`, `uploaded_by_user_id (FK)`, `source_filename`, `total_rows`, `imported_rows`, `invalid_rows`, `status`, `errors_json (JSONB)` |
| `usage_snapshots` | Usage Recon | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `import_batch_id (FK)`, `row_number`, `product_name`, `purchased_seats`, `assigned_seats`, `active_users`, `dormant_users`, `snapshot_date`, `raw_payload (JSONB)` |
| `usage_events` | Ingestion | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `user_email`, `event_type`, `occurred_at` |
| `sla_events` | Ingestion | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `incident_start`, `incident_end`, `downtime_seconds`, `is_excluded` |
| `sla_claims` | SLA Recovery | `id (PK)`, `tenant_id (FK)`, `contract_id (FK)`, `period_start`, `period_end`, `eligible_credit_minor`, `status` |
| `workflows` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `vendor_id (FK)`, `workflow_type`, `status`, `current_node`, `correlation_id`, `idempotency_key`, `state_json (JSONB)`, `proposed_actions_json (JSONB)`, `policy_decision_id (FK)`, `approval_id (FK)`, `UNIQUE(tenant_id, idempotency_key)` |
| `agent_tasks` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `workflow_id (FK)`, `agent_id`, `status`, `input_json`, `result_json`, `evidence_references_json`, `warnings_json`, `proposed_actions_json`, `confidence`, `attempt_number` |
| `workflow_checkpoints` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `workflow_id (FK)`, `thread_id`, `checkpoint_ns`, `checkpoint_id`, `parent_checkpoint_id`, `checkpoint_json (JSONB)`, `metadata_json (JSONB)`, `writes_json (JSONB)`, `UNIQUE(tenant_id, thread_id, checkpoint_ns, checkpoint_id)` |
| `approvals` | Authorization | `id (PK)`, `tenant_id (FK)`, `decision_id (FK)`, `vendor_id (FK)`, `requester_user_id (FK)`, `actor_id`, `action_type`, `resource_type`, `resource_id`, `payload_hash`, `proposed_action_json (JSONB)`, `evaluated_policies_json (JSONB)`, `evidence_references_json (JSONB)`, `status`, `expires_at`, `decided_by_user_id (FK)`, `decided_at`, `decision_comment` |
| `approval_events` | Authorization | `id (PK)`, `tenant_id (FK)`, `approval_id (FK)`, `decision_id (FK)`, `event_type`, `actor_user_id (FK)`, `comment`, `payload_hash`, `occurred_at` |
| `signing_keys` | Authorization | `key_id (PK)`, `algorithm` (`Ed25519`), `public_key_pem`, `key_status` (`ACTIVE` \| `ROTATED` \| `REVOKED`), `created_at`, `expires_at`, `rotated_at` *(public key metadata ONLY—never private keys)* |
| `authorization_tokens` | Authorization | `id (PK)`, `tenant_id (FK)`, `decision_id (FK)`, `approval_id (FK)`, `vendor_id (FK)`, `actor_id`, `action_type`, `resource_type`, `resource_id`, `payload_hash`, `context_hash`, `key_id (FK)`, `nonce (UNIQUE)`, `status` (`ISSUED` \| `REDEEMED` \| `EXPIRED` \| `REVOKED`), `issued_at`, `expires_at`, `redeemed_at`, `redeemed_by_actor_id` |
| `execution_records` | Execution GW | `id (PK)`, `tenant_id (FK)`, `authorization_id (FK, UNIQUE)`, `decision_id (FK)`, `approval_id (FK)`, `vendor_id (FK)`, `idempotency_key`, `actor_id`, `action_type`, `resource_type`, `resource_id`, `payload_hash`, `context_hash`, `request_hash`, `adapter_name`, `external_reference`, `status` (`PENDING` \| `RUNNING` \| `SUCCEEDED` \| `FAILED` \| `UNKNOWN`), `verification_status` (`PENDING` \| `PROVEN` \| `MISMATCH` \| `FAILED` \| `UNVERIFIED`), `result_metadata_json`, `UNIQUE(tenant_id, idempotency_key)` |
| `execution_events` | Execution GW | `id (PK)`, `tenant_id (FK)`, `execution_id (FK)`, `event_type`, `actor_id`, `details_json`, `occurred_at` |
| `verification_records` | Verification | `id (PK)`, `tenant_id (FK)`, `execution_id (FK)`, `adapter_name`, `verification_method`, `verification_status` (`PENDING` \| `PROVEN` \| `VERIFIED` \| `MISMATCH` \| `FAILED` \| `INCONCLUSIVE` \| `UNVERIFIED`), `readback_json`, `evidence_json`, `mismatch_details`, `verified_by_actor_id`, `verified_at` |
| `audit_events` | Audit Ledger | `id (PK)`, `tenant_id (FK)`, `seq_num`, `actor_id`, `event_type`, `entity_type`, `entity_id`, `payload_json (JSONB)`, `payload_hash`, `prev_hash`, `event_hash`, `occurred_at`, `created_at`, `UNIQUE(tenant_id, seq_num)` *(protected by `BEFORE UPDATE OR DELETE` trigger)* |
| `idempotency_records` | Core / GW | `id (PK)`, `tenant_id (FK)`, `scope`, `key`, `request_hash`, `response_json`, `expires_at`, `UNIQUE(tenant_id, scope, key)` |
| `outbox_events` | Orchestrator | `id (PK)`, `tenant_id (FK)`, `event_type`, `payload_json`, `status`, `available_at`, `processed_at` |

---

## 3. Indexing, Transaction Boundaries & Retention

- **Indexing**: Composite `(tenant_id, status)`, `(tenant_id, vendor_id)`, and `(tenant_id, created_at DESC)` on high-volume tables (`invoices`, `usage_events`, `audit_events`, `agent_tasks`).
- **Transaction Boundaries**:
  - Token redemption (`authorization_tokens` `ISSUED -> REDEEMED` where `expires_at > NOW()`) executes atomically in PostgreSQL (`UPDATE ... RETURNING`).
  - `audit_events` sequence increment (`seq_num`) uses per-tenant row-level locking (`SELECT ... FOR UPDATE` on tenant ledger head) to guarantee a strict linear hash chain without forks.
- **Retention**: `audit_events`, `execution_records`, `verification_records`, and `policy_versions` are **append-only / immutable** for compliance.

---

## 4. Future Extensions (Post-MVP)
- `pgvector` embedding column on `contract_clauses` (ADR-003).
- Multi-currency FX rate snapshots table.
- External audit anchor receipts table (ADR-008).
