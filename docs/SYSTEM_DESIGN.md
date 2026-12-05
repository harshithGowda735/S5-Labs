# S5 System Design

## 1. Design Goals

S5 is a **Contract-Aware Autonomous Financial Control Platform** designed with five primary engineering goals:

1. **Deterministic Control Over AI Proposals**: AI agents extract, classify, and summarize unstructured data, but deterministic policies and cryptographic authorization govern all financial and contractual actions.
2. **Modular Monolith Simplicity**: Deployable as a single Python/FastAPI backend + PostgreSQL database + React frontend, with strict internal module boundaries so modules can be developed, tested, and reasoned about independently.
3. **Evidence-First Traceability**: Every policy, recommendation, approval, token, execution, and verification links back to immutable source evidence.
4. **Defense-in-Depth Security**: Prompt-injection resistance, tenant isolation, payload-bound approvals, single-use Ed25519 tokens, idempotency, and hash-chained audit logs.
5. **MVP Realism**: Mock external adapters (payment, SaaS seat API, email notice, SLA claim) for safe end-to-end verification before any live financial credentials are introduced.

---

## 2. Five-Layer Architecture

### Layer 1: Data Ingestion (`ingestion`)
- Receives vendor contracts (PDF/text), MSAs, Order Forms, invoices, ERP spend records, SSO login/activity telemetry, SaaS license allocations, and SLA uptime/incident logs.
- Enforces file size/MIME validation, tenant isolation, SHA-256 content deduplication, provenance metadata, and schema normalization.

### Layer 2: Intelligence & Orchestration (`contract-intelligence`, `spend-intelligence`, `usage-reconciliation`, `renewal-management`, `sla-recovery`, `orchestrator`)
- **Centralized Orchestrator**: Manages workflow state machines, dispatches independent agent tasks in parallel where safe, validates `AgentResult` schemas, and routes `ProposedAction` intents to deterministic services.
- **Specialized Agents**: Bounded, stateless analytical workers with explicit tool allowlists.

### Layer 3: Contract-to-Policy Compiler & Deterministic Policy Engine (`policy-engine`)
- **Compiler**: Converts validated `Obligation` records into versioned `Policy` rules (`MINIMUM_SEAT_COMMITMENT`, `RENEWAL_NOTICE_WINDOW`, `PAYMENT_CAP`, `SLA_CREDIT_FORMULA`, etc.).
- **Policy Engine**: Evaluates every `ProposedAction` deterministically and returns one of four outcomes: `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, or `BLOCK`.

### Layer 4: Authorization & Execution Gateway (`authorization`, `execution-gateway`)
- **Authorization Service**: Classifies risk, manages payload-bound human approvals (`SHA-256`), and mints short-lived, single-use `Ed25519` authorization tokens.
- **Execution Gateway**: The *only* component with adapter interfaces to external systems. Atomically redeems tokens, enforces idempotency keys, and executes adapters.

### Layer 5: Verification & Audit Ledger (`verification`, `audit-ledger`)
- **Verification Service**: Uses independent read-back queries (via `VerificationAgent` / adapter read-back) to prove state changes actually occurred.
- **Audit Ledger & Evidence Graph**: Appends canonical, hash-chained `AuditEvent` records and maintains end-to-end lineage links.

---

## 3. Technology Stack & Justification

| Technology | Role | Why S5 Needs It | Module(s) | MVP? |
| :--- | :--- | :--- | :--- | :--- |
| **Python 3.12+** | Core backend language | Strong typing, async support, rich AI/PDF/crypto ecosystem | All backend | Yes |
| **FastAPI** | REST API framework | Automatic OpenAPI generation, Pydantic integration, async | API / All | Yes |
| **Pydantic v2** | Schema validation | Enforces strict agent I/O, policy schemas, and API contracts | All backend | Yes |
| **SQLAlchemy 2.0** | ORM & query builder | Clean async/sync models, explicit transaction boundaries | All backend | Yes |
| **Alembic** | Schema migrations | Versioned, auditable database evolution | Database | Yes |
| **PostgreSQL 16+** | Primary relational store | ACID transactions, `SKIP LOCKED` task queues, JSONB, RLS/tenant scoping | All backend | Yes |
| **pgvector** | Vector similarity | Semantic clause retrieval across large contract corpora | `contract-intelligence` | Optional (Deferred per ADR-003) |
| **PyMuPDF (`fitz`)** | PDF parsing | Fast, accurate page-level text & image extraction | `ingestion`, `contract-intelligence` | Yes |
| **RapidOCR (`OCREngine`)** | Conditional OCR | Python-native ONNX OCR fallback for scanned/low-quality PDF pages | `ingestion` | Yes (Phase 2) |
| **LLM Abstraction** | Model-agnostic AI client | Structured JSON extraction without vendor lock-in; supports mock mode | `agents` | Yes |
| **LangGraph** | Workflow orchestration *(sole framework)* | Typed `WorkflowState`, conditional routing, PostgreSQL checkpoints, human interrupts *(no LangChain/CrewAI)* | `orchestration` | Yes (Phase 6) |
| **cryptography** | Ed25519 + SHA-256 | Cryptographic token signing and payload/audit hashing | `authorization`, `audit-ledger` | Yes |
| **React + TS + Vite** | Control plane UI | Type-safe Approval Center, Contract & Evidence Explorers | `frontend` | Yes (Phase 9) |
| **Pytest + HTTPX** | Backend testing | Unit, API integration, and security/tamper test suites | `tests` | Yes |
| **Ruff + Mypy** | Linting & static typing | Enforces code quality and type safety in CI | CI / All | Yes |
| **Playwright** | E2E browser testing | Verifies full approval & evidence workflows | `tests` | Yes (Phase 10) |
| **Docker & Docker Compose** | Containerization & local dev | Reproducible PostgreSQL (`s5_postgres_data` volume) + backend + frontend | Infra | Yes (MVP) |

### 3.1 Modular Directory Layout

```text
S5/
├── frontend/
│   ├── src/
│   ├── public/
│   └── Dockerfile
├── backend/
│   ├── app/
│   │   ├── agents/          # Bounded AI agents (no direct DB or execution creds)
│   │   ├── api/             # FastAPI routers (/api/v1/*) & health endpoints
│   │   ├── orchestration/   # Centralized workflow & task state machines
│   │   ├── modules/         # Domain modules with repository/service boundaries
│   │   ├── core/            # Config, logging, security, crypto primitives
│   │   ├── database/        # SQLAlchemy engine, session, base models
│   │   └── main.py          # FastAPI application entrypoint
│   ├── tests/
│   └── Dockerfile
├── docs/
├── docker-compose.yml
├── .env.example
└── README.md
```

Database access is strictly encapsulated behind module-specific repositories or service interfaces; agents must never access unrestricted database sessions or execution credentials.

---

## 4. Transactional Outbox & Background Processing

To avoid introducing Kafka, Redis, or Kubernetes in the MVP while maintaining reliable event delivery:
- State changes and `outbox_events` rows are written in the **same PostgreSQL transaction**.
- Background orchestration runs inside the backend initially (`SELECT ... FOR UPDATE SKIP LOCKED`); a separate worker container may be introduced later only if background throughput requires it, without duplicating business logic between API and worker processes.
- All handlers are idempotent so at-least-once delivery is safe.
