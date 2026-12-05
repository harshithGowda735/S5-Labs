# S5 Implementation Plan

This document details the phased engineering plan for **S5** across **Phase 0 through Phase 10**. All tasks are tracked chronologically in [DEVELOPMENT_TRACKER.md](DEVELOPMENT_TRACKER.md).

---

## Phase 0 — Architecture & Foundation
- Repository inspection & assessment (`docs/PROJECT_ASSESSMENT.md`).
- Complete documentation system, module ownership, ADRs, API/DB specs, Mermaid diagrams, `.env.example`, GitHub templates, and CI hygiene workflow.
- Docker & Docker Compose foundation (`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.dockerignore`).

## Phase 1 — Backend Foundation
- Initialize `backend/` (`pyproject.toml`, `app/{agents,api,orchestration,modules,core,database,main.py}`, `tests/`, FastAPI app, Pydantic settings, structured JSON logger with redaction).
- PostgreSQL connection + Alembic migrations (`tenants`, `users`, `vendors`, `agents`, `idempotency_records`, `outbox_events`) behind module-specific repositories.
- JWT auth + strict `tenant_id` dependency injection + `/health/live`, `/health/ready` + HTTPX test client.

## Phase 2 — Contract Intelligence
- `ingestion`: PDF upload endpoint, MIME/size validation, SHA-256 deduplication, PyMuPDF page-level extraction.
- `contract-intelligence`: `LLMProvider` abstraction + `MockLLMProvider`, `ContractAgent` clause/obligation extraction with page-level excerpt verification, human review queue.

## Phase 3 — Contract-to-Policy Compiler & Deterministic Policy Engine
- `policy-engine`: Obligation-to-Policy compiler (`MINIMUM_SEAT_COMMITMENT`, `RENEWAL_NOTICE_WINDOW`, `PAYMENT_CAP`, `SLA_CREDIT_FORMULA`), policy versioning & activation, 4-outcome deterministic evaluator (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).

## Phase 4 — Spend & Usage Intelligence
- `spend-intelligence`: Invoice/ERP ingestion, normalized fingerprint deduplication, contract cap matching, statistical anomaly detection, `SpendAgent`.
- `usage-reconciliation`: SSO/license ingestion, dormancy classification, minimum-seat commitment protection, `UsageAgent`.

## Phase 5 — Renewal & SLA Intelligence
- `renewal-management`: Timezone-aware notice deadline calculator, renewal risk scoring, `RenewalAgent` brief & draft notice generation.
- `sla-recovery`: SLA event ingestion, exclusion-window filtering, contract-specific credit formula evaluator, `SLAAgent` claim preparation.

## Phase 6 — Orchestration, Authorization & Security
- `orchestration`: LangGraph workflow graph (`WorkflowState`, nodes, conditional edges, PostgreSQL checkpointing, human-in-the-loop pause/resume). No LangChain or CrewAI.
- `authorization`: Agent identity scopes, risk-adaptive classification, payload-bound human approval (`SHA-256`), `Ed25519` single-use token minting & atomic PostgreSQL redemption, replay protection.

## Phase 7 — Execution Gateway & Independent Verification
- `execution-gateway`: Adapter interfaces + MVP mock adapters (`MockPaymentAdapter`, `MockSeatAdapter`, `MockNoticeAdapter`, `MockSLAAdapter`), idempotency enforcement.
- `verification`: `VerificationService` + `VerificationAgent` independent read-back verification (`PROVEN`, `MISMATCH`, `FAILED`).

## Phase 8 — Audit Ledger & Evidence Graph
- `audit-ledger`: Append-only `audit_events` with per-tenant `SELECT ... FOR UPDATE` hash chaining, chain verification endpoint/CLI, and end-to-end Evidence Graph queries.

## Phase 9 — Frontend & Integration
- Initialize `frontend/` (React, TypeScript, Vite) with Vendor Overview, Contract Explorer, Usage & Spend views, Renewal Timeline, Approval Center, Execution History, and Evidence Explorer.

## Phase 10 — Testing & Release
- Full unit, integration, security/tamper, and Playwright E2E test suites; documentation review; deployment & release checklist.
