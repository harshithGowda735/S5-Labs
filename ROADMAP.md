# S5 Product & Engineering Roadmap

This roadmap outlines the phased evolution of **S5** from architectural foundation (Phase 0) to a testable, production-oriented open-source release (Phase 10).

For granular tasks, dependencies, and status tracking, see [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) and [docs/DEVELOPMENT_TRACKER.md](docs/DEVELOPMENT_TRACKER.md).

---

## Phase Overview

| Phase | Name | Goal | Status |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Architecture & Foundation | Documentation, ADRs, schema/API contracts, module ownership, CI skeleton | `IN_PROGRESS` |
| **Phase 1** | Backend Foundation | FastAPI app, PostgreSQL + Alembic, tenant isolation, auth, logging | `NOT_STARTED` |
| **Phase 2** | Contract Intelligence | Document upload, PyMuPDF parsing, clause extraction, human validation | `NOT_STARTED` |
| **Phase 3** | Contract-to-Policy Compiler | Obligation normalization, versioned policies, deterministic policy engine | `NOT_STARTED` |
| **Phase 4** | Spend & Usage Intelligence | Invoice/ERP/SSO ingestion, license reconciliation, seat floor protection, anomalies | `NOT_STARTED` |
| **Phase 5** | Renewal & SLA Intelligence | Notice deadline monitoring, SLA uptime evaluation, contract credit claims | `NOT_STARTED` |
| **Phase 6** | Orchestration, Authorization & Security | LangGraph workflow orchestration + PostgreSQL checkpoints, agent identity, payload-bound approvals, Ed25519 tokens, replay/idempotency | `NOT_STARTED` |
| **Phase 7** | Execution & Verification | Mock external adapters (payment, seats, notice, SLA) + independent read-back verification | `NOT_STARTED` |
| **Phase 8** | Audit & Evidence Graph | Hash-chained audit ledger, evidence lineage graph, verification CLI/API | `NOT_STARTED` |
| **Phase 9** | Frontend & Integration | React + TypeScript + Vite console for contracts, approvals, renewals, evidence | `NOT_STARTED` |
| **Phase 10** | Testing & Release | Full unit, integration, security, and Playwright E2E suites; release prep | `NOT_STARTED` |

---

## Milestone Principles

1. **No phase skips security invariants.** Tenant isolation, schema validation, and audit logging are built into Phase 1, not bolted on in Phase 10.
2. **Mocked external adapters for MVP.** Phases 6–7 use deterministic mock adapters for payments, SaaS seat APIs, email notices, and SLA claims. Real provider integrations follow only after full verification and security testing.
3. **Modular monolith first.** All backend modules live in a single deployable FastAPI service with strict internal boundaries.
