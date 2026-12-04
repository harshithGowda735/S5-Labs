# S5 Development Tracker

**Status Legend:** `NOT_STARTED` | `IN_PROGRESS` | `BLOCKED` | `IN_REVIEW` | `COMPLETED`  
**Rule:** Never mark a task `COMPLETED` until all acceptance criteria and required tests pass.

---

| Task ID | Phase | Description | Module | Priority | Dependencies | Acceptance Criteria | Test Requirements | Status | Assignee | Issue / PR |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `P0-001` | Phase 0 | Inspect repo & create `PROJECT_ASSESSMENT.md` | `docs` | P0 | — | Accurate inventory distinguishing implemented vs planned | Manual verification | `COMPLETED` | Architecture | — |
| `P0-002` | Phase 0 | Create root governance, `README.md`, `ARCHITECTURE.md`, `AGENTS.md`, `SECURITY.md` | `docs` | P0 | `P0-001` | Consistent, zero fabricated claims | Link & syntax check | `COMPLETED` | Architecture | — |
| `P0-003` | Phase 0 | Create core `docs/` specs, 6 agent specs, 11 module guides, 10 diagrams, ADRs | `docs` | P0 | `P0-002` | All modules have `README.md` + `CONTRIBUTING.md`; Mermaid valid | Link & Mermaid check | `COMPLETED` | Architecture | — |
| `P0-004` | Phase 0 | Align official tech stack & add Docker Compose dev setup | `infra` | P0 | `P0-003` | `docker-compose.yml`, Dockerfiles, `.dockerignore`, `.env.example`, docs updated | Link & hygiene check | `COMPLETED` | Architecture | — |
| `P1-001` | Phase 1 | Initialize `backend/app/` modular monolith (`api`, `agents`, `orchestration`, `modules`, `core`, `database`) with Ruff, Mypy, Pytest, HTTPX | `core` | P0 | `P0-004` | `uvicorn` starts, `ruff` & `mypy` pass | HTTPX health check test | `NOT_STARTED` | Unassigned | — |
| `P1-002` | Phase 1 | Setup PostgreSQL, SQLAlchemy 2.0, Alembic & core tenant/user/vendor models | `core` | P0 | `P1-001` | `alembic upgrade head` succeeds cleanly | Migration & DB test | `NOT_STARTED` | Unassigned | — |
| `P1-003` | Phase 1 | Implement JWT auth, `tenant_id` isolation dependency, structured logging | `core` | P0 | `P1-002` | Cross-tenant access rejected; secrets redacted in logs | Auth & tenant isolation tests | `NOT_STARTED` | Unassigned | — |
| `P2-001` | Phase 2 | Implement PDF upload, MIME/size check, SHA-256 dedup, PyMuPDF page extraction | `ingestion` | P0 | `P1-003` | Duplicate PDF rejected/deduped; page text stored | Unit + API upload tests | `NOT_STARTED` | Unassigned | — |
| `P2-002` | Phase 2 | Implement `LLMProvider` protocol + deterministic `MockLLMProvider` | `agents` | P0 | `P1-001` | Structured JSON output validated via Pydantic | Unit tests with mock | `NOT_STARTED` | Unassigned | — |
| `P2-003` | Phase 2 | Implement `ContractAgent` clause extraction + page excerpt verification + review queue | `contract-intelligence` | P0 | `P2-001`, `P2-002` | Unverified excerpts flagged; low confidence -> `NEEDS_REVIEW` | Extraction & injection tests | `NOT_STARTED` | Unassigned | — |
| `P3-001` | Phase 3 | Implement Contract-to-Policy Compiler & versioned `Policy` lifecycle | `policy-engine` | P0 | `P2-003` | Only `APPROVED` obligations compile to `ACTIVE` policy | Compiler unit tests | `NOT_STARTED` | Unassigned | — |
| `P3-002` | Phase 3 | Implement Deterministic Policy Engine (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`) | `policy-engine` | P0 | `P3-001` | Hard `BLOCK` non-overridable; deterministic order enforced | 100% branch coverage tests | `NOT_STARTED` | Unassigned | — |
| `P4-001` | Phase 4 | Implement invoice/ERP ingestion, fingerprint dedup, cap matcher, anomaly detector | `spend-intelligence` | P1 | `P3-001` | Duplicate invoice blocked; minor-unit math exact | Dedup & anomaly tests | `NOT_STARTED` | Unassigned | — |
| `P4-002` | Phase 4 | Implement `SpendAgent` summary & anomaly explanation | `spend-intelligence` | P1 | `P4-001`, `P2-002` | Structured `AgentResult`; zero LLM arithmetic | Mocked LLM unit tests | `NOT_STARTED` | Unassigned | — |
| `P4-003` | Phase 4 | Implement SSO/license ingestion, dormancy classification, min-seat floor enforcer | `usage-reconciliation` | P1 | `P3-001` | `25/16/min=20 -> removable=5` (never `< 20`) | Seat floor & recon tests | `NOT_STARTED` | Unassigned | — |
| `P4-004` | Phase 4 | Implement `UsageAgent` seat optimization proposals | `usage-reconciliation` | P1 | `P4-003`, `P2-002` | Proposals respect `committed_min_seats` | Agent schema & floor tests | `NOT_STARTED` | Unassigned | — |
| `P5-001` | Phase 5 | Implement timezone-aware renewal deadline calculator & `RenewalAgent` | `renewal-management` | P1 | `P3-001`, `P4-001`, `P4-003` | DST/business-day math exact; notice gated | Deadline & gating tests | `NOT_STARTED` | Unassigned | — |
| `P5-002` | Phase 5 | Implement SLA event ingestion, exclusion filtering, contract credit formula evaluator | `sla-recovery` | P1 | `P3-001` | Multiple contract formulas supported; `Decimal` math | Formula & exclusion tests | `NOT_STARTED` | Unassigned | — |
| `P5-003` | Phase 5 | Implement `SLAAgent` breach analysis & claim draft generation | `sla-recovery` | P1 | `P5-002`, `P2-002` | Structured claim candidate; no unapproved submission | Agent & claim tests | `NOT_STARTED` | Unassigned | — |
| `P6-001` | Phase 6 | Implement Centralized Orchestrator (`workflows`, `agent_tasks`, `outbox_events`) | `orchestrator` | P0 | `P3-002` | State machines, timeouts, retries, approval pauses work | Workflow integration tests | `NOT_STARTED` | Unassigned | — |
| `P6-002` | Phase 6 | Implement risk classification, canonical SHA-256 hashing, payload-bound `Approval`s | `authorization` | P0 | `P6-001` | Hash mismatch on approval returns `409` | Tamper & approval tests | `NOT_STARTED` | Unassigned | — |
| `P6-003` | Phase 6 | Implement `Ed25519` single-use token minting & atomic DB redemption | `authorization` | P0 | `P6-002` | Concurrent replay yields 1 success + 1 `403` | Concurrency & replay tests | `NOT_STARTED` | Unassigned | — |
| `P7-001` | Phase 7 | Implement `ExecutionGateway`, idempotency, & `MockPaymentAdapter` | `execution-gateway` | P0 | `P6-003` | Unauthorized rejected; duplicate `Idempotency-Key` safe | Gateway & idempotency tests | `NOT_STARTED` | Unassigned | — |
| `P7-002` | Phase 7 | Implement `MockSeatAdapter`, `MockNoticeAdapter`, `MockSLAAdapter` | `execution-gateway` | P1 | `P7-001` | All adapters support `execute` and `read_back` | Adapter round-trip tests | `NOT_STARTED` | Unassigned | — |
| `P7-003` | Phase 7 | Implement `VerificationService` & `VerificationAgent` independent read-back | `verification` | P0 | `P7-001` | Detects `PROVEN`, `MISMATCH`, and `FAILED` | Verification & mismatch tests | `NOT_STARTED` | Unassigned | — |
| `P8-001` | Phase 8 | Implement `AuditLedgerService` with per-tenant `SHA-256` hash chaining | `audit-ledger` | P0 | `P1-002` | Append-only; row tampering breaks `verify_tenant_chain` | Chain & concurrency tests | `NOT_STARTED` | Unassigned | — |
| `P8-002` | Phase 8 | Implement Evidence Graph query API (`Clause -> Verification`) | `audit-ledger` | P1 | `P8-001`, `P7-003` | Full lineage returned per resource | Evidence graph API tests | `NOT_STARTED` | Unassigned | — |
| `P9-001` | Phase 9 | Initialize `frontend/` (React, TypeScript, Vite) & API client | `frontend` | P1 | `P1-003` | App builds cleanly (`tsc`, `vite build`) | Component smoke tests | `NOT_STARTED` | Unassigned | — |
| `P9-002` | Phase 9 | Build Vendor, Contract Explorer, Usage/Spend, Renewal Timeline views | `frontend` | P1 | `P9-001`, `P5-001` | All views render live API data | Vitest component tests | `NOT_STARTED` | Unassigned | — |
| `P9-003` | Phase 9 | Build Approval Center, Execution History, Evidence Explorer views | `frontend` | P1 | `P9-001`, `P8-002` | Payload hash displayed & confirmed on approval | Approval UI tests | `NOT_STARTED` | Unassigned | — |
| `P10-001` | Phase 10 | Full security & tamper test suite + Playwright E2E workflows | `tests` | P0 | `P9-003` | All unit, integration, security, E2E tests pass | Full CI suite green | `NOT_STARTED` | Unassigned | — |
| `P10-002` | Phase 10 | Documentation review, `CHANGELOG.md` update, v0.1.0 release prep | `docs` | P1 | `P10-001` | Docs match actual implementation 100% | CI hygiene + review | `NOT_STARTED` | Unassigned | — |
