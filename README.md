# S5-Labs

**Contract-Aware Autonomous Financial Control Platform**

S5-Labs transforms vendor contracts into executable policies, reconciles SaaS spending and usage, and governs AI-proposed financial actions through deterministic decisions, human approval, controlled execution and verifiable audit.

**AI proposes. Deterministic policies decide. Authorization controls. Execution acts. Verification proves.**

---

## Overview

Enterprises manage SaaS agreements, invoices, seat utilization, renewal deadlines, and SLA commitments across disconnected systems. Static PDF contracts sit separate from billing and license telemetry, leading to unchecked renewals, missed SLA credits, and seat reductions that violate contractual minimums.

S5-Labs connects contractual obligations directly to spend and usage reality—and enforces a strict governance boundary around automated actions. Rather than giving AI agents direct payment or vendor admin credentials, S5-Labs separates analytical proposals from deterministic policy evaluation, human approval, single-use cryptographic authorization, isolated execution, and independent verification.

---

## Core Capabilities

1. **Contract Intelligence** — Extracts structured commercial obligations from contract pages using an injected LLM provider abstraction (`OpenAICompatibleLLMProvider` or `MockLLMProvider`), paired with deterministic verbatim-page grounding and human validation (`backend/app/modules/contract_intelligence/`). *Requires `S5_LLM_PROVIDER=openai_compatible` and `S5_LLM_API_KEY` for live extraction; defaults to `disabled` (`503`).*
2. **Document Extraction and Evidence** — Ingests vendor PDFs with SHA-256 deduplication and extracts page-level text via PyMuPDF with conditional RapidOCR fallback in an isolated worker process (`backend/app/modules/ingestion/`).
3. **Spend and Usage Intelligence** — Imports spend and SaaS utilization CSV batches, detects duplicate invoices via normalized fingerprints, and calculates safe seat reductions above contractual minimum-seat floors (`backend/app/modules/spend_intelligence/`, `usage_reconciliation/`, `reconciliation/`).
4. **Contract-to-Policy Compilation** — Deterministically compiles human-validated obligations into versioned, immutable policies with draft, approval, active, superseded, and deactivated lifecycles (`backend/app/modules/policy_engine/compiler.py`).
5. **Deterministic Policy Decision Engine** — Evaluates proposed actions against active policy versions to produce immutable `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, or `BLOCK` decisions (`backend/app/modules/policy_engine/decision_service.py`).
6. **Human Approval Workflow** — Routes `STEP_UP` decisions into payload-bound approval requests hashed with SHA-256 and enforces self-approval prevention (`backend/app/modules/authorization/service.py`).
7. **Cryptographic Authorization** — Issues short-lived, single-use Ed25519 authorization tokens bound to canonical payload/context hashes and redeemed atomically in PostgreSQL (`backend/app/modules/authorization/token_service.py`).
8. **Secure Execution Gateway** — Isolates side effects behind `ExecutionGatewayService` with idempotency keys and `UNKNOWN` timeout states (`backend/app/modules/execution_gateway/`). *Currently uses `DeterministicMockAdapter`; live SaaS and payment connectors are not yet implemented.*
9. **Independent Execution Verification** — Separates execution status from verification status via independent read-back checks and safe `UNKNOWN` reconciliation (`backend/app/modules/verification/`).
10. **Tamper-Evident Audit** — Persists lifecycle events into a per-tenant serialized SHA-256 hash-chained `audit_events` table protected by a PostgreSQL `BEFORE UPDATE OR DELETE` immutability trigger (`backend/app/modules/audit/`).
11. **LangGraph Agent Orchestration** — Orchestrates stateful analytical workflows (`CONTRACT_ANALYSIS`, `SPEND_ANALYSIS`, `USAGE_ANALYSIS`, `RENEWAL_ANALYSIS`, `SLA_ANALYSIS`, `FULL_GOVERNANCE_REVIEW`) with conditional routing and PostgreSQL checkpoint persistence (`backend/app/modules/orchestration/`).
12. **Authentication and Session Management** — Provides Argon2id password verification, short-lived JWT access tokens (in-memory on the frontend), rotating `HttpOnly` refresh cookies with reuse detection, CSRF/Origin checks, and tenant-scoped user provisioning (`backend/app/modules/auth/`, `backend/app/api/auth.py`).

---

## How It Works

1. Upload vendor contracts (PDF).
2. Extract contractual text and page-level evidence.
3. Validate extracted obligations through human review.
4. Reconcile imported spend and SaaS usage against validated obligations.
5. Compile validated obligations into versioned active policies.
6. Run specialized LangGraph workflows to analyze records and propose bounded actions.
7. Evaluate every proposed action deterministically (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).
8. Route `STEP_UP` outcomes to human approval (blocking self-approval and payload tampering).
9. Issue scoped, single-use Ed25519 cryptographic authorization tokens.
10. Execute permitted actions exclusively through the Execution Gateway.
11. Independently verify execution outcomes via read-back checks.
12. Record full lineage in the tamper-evident audit ledger.

```mermaid
flowchart LR
    Upload["1. Upload PDF & Telemetry"] --> Extract["2. Extract Text & Obligations"]
    Extract --> Validate["3. Human Obligation Validation"]
    Validate --> Compile["4. Compile Versioned Policies"]
    Validate --> Reconcile["5. Spend & Usage Reconciliation"]
    Compile --> Agents["6. LangGraph Agent Proposals"]
    Reconcile --> Agents
    Agents --> Policy["7. Deterministic Policy Decision"]
    Policy -->|ALLOW| Authz["9. Ed25519 Single-Use Token"]
    Policy -->|STEP_UP| Approval["8. Human Approval (Payload-Bound)"]
    Approval -->|APPROVED| Authz
    Policy -->|BLOCK / RETRIEVE_MORE| Hold["Held / Needs Review"]
    Authz --> Gateway["10. Execution Gateway"]
    Gateway --> Verify["11. Independent Verification"]
    Verify --> Audit["12. SHA-256 Hash-Chained Audit Ledger"]
```

---

## System Architecture

S5-Labs is implemented as a **modular monolith**—not microservices. All backend modules run inside a single FastAPI application sharing one PostgreSQL database, with strict module boundaries and tenant-scoped data access.

- **Frontend (`frontend/`)**: React + TypeScript + Vite application providing the public product website (`/`), email/password login (`/login`), and the authenticated financial control console (`/overview`, `/contracts`, `/vendors`, `/spend-usage`, `/policies`, `/workflows`, `/decisions`, `/approvals`, `/executions`, `/audit`).
- **Backend (`backend/`)**: Python 3.12 + FastAPI REST API (`/api/v1`) executing synchronous request workflows.
- **Persistence (`PostgreSQL`)**: Single relational database storing domain records, sessions, revoked access JTIs, LangGraph checkpoints, and hash-chained audit events.
- **ORM & Migrations (`SQLAlchemy 2.0 + Alembic`)**: Declarative models under `backend/app/database/models/` managed by 16 Alembic migrations.
- **Agent Orchestration (`LangGraph`)**: `StateGraph(WorkflowState)` compiled with `PostgresWorkflowCheckpointSaver` (`workflow_checkpoints` table).
- **Authentication**: Argon2id credential hashing (`user_credentials`), PyJWT access tokens, and SHA-256 hashed refresh-token families (`user_sessions`).
- **Cryptographic Authorization**: Isolated `KeyManagementProvider` signing single-use Ed25519 envelopes (`cryptography`).
- **Document Processing**: PyMuPDF (`fitz`) structural extraction with conditional `RapidOCREngine` (`rapidocr-onnxruntime`) running in an isolated `multiprocessing` worker.

```mermaid
flowchart TB
    FE["React 19 + TypeScript + Vite (Public & Console UI)"] -->|"HTTPS JSON + HttpOnly Cookie + X-CSRF-Token"| API["FastAPI Modular Monolith (/api/v1)"]
    API --> Auth["AuthService (Argon2id + PyJWT + Refresh Rotation)"]
    API --> Ingest["Ingestion & Contract Intelligence (PyMuPDF, RapidOCR, LLMProvider)"]
    API --> Recon["Spend, Usage & Reconciliation Services"]
    API --> LG["LangGraph StateGraph (Orchestration & Checkpoints)"]
    API --> Gov["Policy Engine, ApprovalService & Ed25519 Authorization"]
    API --> Exec["ExecutionGatewayService -> VerificationService -> AuditLedgerService"]
    Auth & Ingest & Recon & LG & Gov & Exec --> PG[("PostgreSQL 16 (SQLAlchemy 2.0 + Alembic)")]
    Ingest --> LocalFS[("LocalDocumentStorage (./var/documents)")]
    Ingest -.->|"Optional (when S5_LLM_PROVIDER=openai_compatible)"| LLM["OpenAI-Compatible Chat Completions API"]
```

---

## Agent Architecture and AI Provider Status

All five specialized agents in `backend/app/modules/orchestration/agents.py` share a uniform `AnalyticalAgent` interface and return typed `AgentResult` envelopes:

| Agent (`agent_id`) | Implementation Type | External LLM Call? | Data Sources & Services Used |
| :--- | :--- | :--- | :--- |
| **Contract Agent** (`contract_agent`) | Deterministic Python | No | Queries validated `ContractObligation` and `Document` records |
| **Spend Agent** (`spend_agent`) | Deterministic Python | No | Queries `Vendor` / `SpendRecord` and calls `ReconciliationService` |
| **Usage Agent** (`usage_agent`) | Deterministic Python | No | Queries `UsageSnapshot` and calls `ReconciliationService` |
| **Renewal Agent** (`renewal_agent`) | Deterministic Python | No | Filters validated `RENEWAL_*` obligations and notice metadata |
| **SLA Agent** (`sla_agent`) | Deterministic Python | No | Compares observed uptime (`Decimal`) against validated `SLA_*` thresholds |

- **What LangGraph handles**: `build_workflow_graph()` (`backend/app/modules/orchestration/graph.py`) manages typed `WorkflowState`, agent execution, retry loops (`max_retries`), conditional routing, `PolicyDecisionService` evaluation, `ApprovalService` `STEP_UP` routing, and PostgreSQL checkpointing (`PostgresWorkflowCheckpointSaver`).
- **Where an LLM provider IS used**: Only `ContractIntelligenceService.extract_obligations()` (`backend/app/modules/contract_intelligence/service.py`) uses `LLMProvider` (`backend/app/modules/contract_intelligence/llm.py`) for structured JSON extraction from contract pages.
- **OpenAI / Gemini status**:
  - `OpenAICompatibleLLMProvider` makes HTTP POST calls to `{S5_LLM_BASE_URL}/chat/completions` using `S5_LLM_API_KEY` when `S5_LLM_PROVIDER=openai_compatible`.
  - No API key is configured in the repository (`S5_LLM_PROVIDER` defaults to `"disabled"`, failing closed with `503 LLM_NOT_CONFIGURED`).
  - No native Google Gemini SDK/client exists in the codebase; Gemini would require an OpenAI-compatible endpoint supporting `json_schema` output or a dedicated `LLMProvider` implementation.

---

## Technology Stack

| Layer | Technologies & Verified Dependency Constraints |
| :--- | :--- |
| **Frontend** | React `^19.0.0`, React DOM `^19.0.0`, React Router `^7.1.5`, TypeScript `^5.7.3`, Vite `^6.1.0` |
| **Backend** | Python `>=3.12`, FastAPI `>=0.115.0`, Uvicorn `>=0.32.0`, Pydantic `>=2.9.0`, pydantic-settings `>=2.6.0`, python-multipart `>=0.0.12` |
| **Database** | PostgreSQL (`postgres:16-alpine` in `docker-compose.yml`), `psycopg[binary] >=3.2.0` |
| **ORM & Migrations** | SQLAlchemy `>=2.0.35`, Alembic `>=1.14.0` |
| **AI Orchestration** | LangGraph `>=1.0.0` |
| **Document Processing** | PyMuPDF (`pymupdf >=1.24.0`), RapidOCR (`rapidocr-onnxruntime >=1.3.0`) |
| **Auth & Security** | PyJWT `>=2.9.0`, `argon2-cffi >=23.1.0`, `cryptography >=43.0.0` (Ed25519) |
| **Testing & Quality** | Pytest `>=8.3.0`, pytest-asyncio `>=0.24.0`, HTTPX `>=0.27.0`, Ruff `>=0.7.0`, Mypy `>=1.13.0`, Vitest `^3.0.5`, Testing Library, ESLint `^9.20.0`, Prettier `^3.5.0` |
| **Containers** | Docker & Docker Compose (`docker-compose.yml` for local stack) |

---

## Repository Structure

```text
S5 Labs/
├── backend/
│   ├── alembic/                 # Alembic configuration & 16 schema migrations
│   ├── app/
│   │   ├── api/                 # FastAPI routers (auth, documents, obligations, policies, workflows, etc.)
│   │   ├── core/                # Settings, PyJWT/Argon2 primitives, auth dependencies, logging, errors
│   │   ├── database/            # SQLAlchemy 2.0 session, base models, tenant scoping, ORM models
│   │   ├── modules/             # Modular monolith domain services (orchestration, policy_engine, etc.)
│   │   └── main.py              # FastAPI application factory & lifespan
│   ├── tests/                   # Pytest unit & PostgreSQL integration test suites
│   ├── Dockerfile               # Local dev backend container definition
│   └── pyproject.toml           # Python dependencies, pytest, ruff, and mypy config
├── frontend/
│   ├── src/
│   │   ├── api/                 # Typed Fetch ApiClient & S5 API bindings
│   │   ├── auth/                # AuthContext (in-memory access token + silent refresh)
│   │   ├── components/          # Public site visuals & authenticated console layout/controls
│   │   ├── hooks/               # Scroll reveal & reduced-motion hooks
│   │   ├── pages/               # Public HomePage, LoginPage, and authenticated console pages
│   │   ├── styles/              # Approved S5-Labs forest-green/ivory design system
│   │   └── test/                # Vitest + Testing Library integration tests
│   ├── Dockerfile               # Local dev frontend container definition
│   └── package.json             # Frontend scripts & dependencies
├── docs/                        # Detailed architecture, API, DB, security, and module specs
├── docker-compose.yml           # Local PostgreSQL, backend, and frontend services
├── AGENTS.md                    # Mandatory agent engineering charter & prohibitions
├── ARCHITECTURE.md              # Top-level system architecture reference
├── CONTRIBUTING.md              # Branching, commit, and security review guidelines
├── SECURITY.md                  # Security policy and vulnerability reporting
└── LICENSE                      # Apache License 2.0
```

---

## Local Development Setup

### 1. Prerequisites

- Python 3.12+
- Node.js 20+ and npm
- PostgreSQL 16+ (or Docker Desktop to run `postgres:16-alpine`)

### 2. Clone the Repository

```powershell
git clone <repository-url>
cd "S5 Labs"
```

### 3. Start PostgreSQL

Using Docker Compose (database only):

```powershell
docker compose up -d postgres
```

Ensure both development and test databases (`s5_dev` and `s5_test` if running tests) exist and match your `DATABASE_URL` / `TEST_DATABASE_URL`.

### 4. Install Backend Dependencies & Configure Environment

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Set required environment variables in your shell or `backend/.env` (see [Environment Variables](#environment-variables) below):

```powershell
$env:DATABASE_URL = "postgresql+psycopg://s5_user:s5_dev_password@localhost:5432/s5_dev"
$env:JWT_SECRET_KEY = "replace-with-a-32-plus-byte-random-secret"
```

### 5. Run Alembic Migrations & Start FastAPI

```powershell
alembic upgrade head
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --reload
```

### 6. Install Frontend Dependencies & Start Vite

In a new terminal from the repository root:

```powershell
cd frontend
npm install
```

Vite proxies `/api` and `/health` to `http://localhost:8000` by default (`frontend/vite.config.ts`), so `VITE_API_BASE_URL` is optional locally. Start the dev server:

```powershell
npm run dev
```

Open `http://localhost:5173/`. Because public registration is disabled, provision an initial tenant/user via `AuthService.provision_user()` before signing in at `/login`.

---

## Environment Variables

All backend settings are defined in `Settings` (`backend/app/core/config.py`).

### Database

| Variable | Purpose | Requirement | Notes |
| :--- | :--- | :--- | :--- |
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection string | Required (has local dev default) | Must use `postgresql+psycopg://...` in production |
| `DATABASE_POOL_SIZE` | SQLAlchemy connection pool size | Optional (default `10`) | Tune to stay within managed PostgreSQL limits |
| `DATABASE_MAX_OVERFLOW` | Max overflow connections per worker | Optional (default `20`) | Tune alongside `DATABASE_POOL_SIZE` |
| `DB_READINESS_TIMEOUT_SECONDS` | `/health/ready` DB connect timeout | Optional (default `2.0`) | Seconds |
| `TEST_DATABASE_URL` | Dedicated `*_test` PostgreSQL DB for Pytest | Required for integration tests | Never point to `s5_dev` or production |

### Authentication, Cookies & CORS

| Variable | Purpose | Requirement | Notes |
| :--- | :--- | :--- | :--- |
| `JWT_SECRET_KEY` | HMAC secret for signing/verifying access JWTs | Required for login & protected APIs | Use ≥32 random bytes; fails closed if unset |
| `JWT_ISSUER` / `JWT_AUDIENCE` | Expected `iss` and `aud` JWT claims | Optional (defaults `s5-auth`, `s5-api`) | Keep aligned across issuer/verifier |
| `JWT_ALLOWED_ALGORITHMS` | Permitted JWT signing algorithms | Optional (default `["HS256"]`) | `none` is rejected |
| `JWT_ACCESS_TOKEN_TTL_SECONDS` | Access JWT lifetime | Optional (default `900`) | Seconds (60–86400) |
| `REFRESH_TOKEN_TTL_SECONDS` | Refresh session lifetime | Optional (default `1209600`) | Seconds (14 days) |
| `AUTH_COOKIE_SECURE` | Sets `Secure` flag on refresh/CSRF cookies | **Required `true` in production** | Defaults to `false` for local HTTP |
| `AUTH_COOKIE_SAMESITE` | Cookie `SameSite` policy (`lax`, `strict`, `none`) | Optional (default `lax`) | Use `none` (+ `AUTH_COOKIE_SECURE=true`) if cross-origin |
| `AUTH_MAX_FAILED_ATTEMPTS` / `AUTH_LOCKOUT_SECONDS` | Account lockout thresholds | Optional (`5` attempts, `900`s) | Applied atomically in PostgreSQL |
| `AUTH_RATE_LIMIT_MAX_ATTEMPTS` / `AUTH_RATE_LIMIT_WINDOW_SECONDS` | Sliding-window login rate limits | Optional (`20` / `300`s) | Process-local in memory |
| `CORS_ALLOW_ORIGINS` | Allowed browser origins & `Origin` check | **Required in production** | Defaults to `localhost:5173` / `127.0.0.1:5173` |

### Cryptographic Authorization

| Variable | Purpose | Requirement | Notes |
| :--- | :--- | :--- | :--- |
| `S5_ED25519_KEY_ID` | Active Ed25519 signing key identifier | Optional (default `s5-dev-ed25519-1`) | Rotate via `trusted_public_keys_json` |
| `S5_ED25519_PRIVATE_KEY_PEM` | PEM-encoded Ed25519 private key | Required for token issuance | Store in secret manager; fails closed (`503`) if unset |
| `S5_ED25519_TRUSTED_PUBLIC_KEYS_JSON` | JSON map of `{key_id: public_key_pem}` | Required for rotated/multi-key verification | Non-secret public keys |
| `S5_AUTHZ_TOKEN_TTL_SECONDS` | Ed25519 authorization envelope TTL | Optional (default `120`) | Seconds (5–900) |

### AI Provider & Document Processing

| Variable | Purpose | Requirement | Notes |
| :--- | :--- | :--- | :--- |
| `S5_LLM_PROVIDER` | Obligation extraction provider (`disabled`, `openai_compatible`, `mock`) | Optional (default `disabled`) | Not configured yet in deployment; `disabled` returns `503` on extraction |
| `S5_LLM_API_KEY` | API key for `openai_compatible` endpoint | Required if `S5_LLM_PROVIDER=openai_compatible` | Not configured yet |
| `S5_LLM_BASE_URL` / `S5_LLM_MODEL` | OpenAI-compatible base URL & model | Optional (`https://api.openai.com/v1`, `gpt-4o-mini`) | Used by `OpenAICompatibleLLMProvider` |
| `S5_DOCUMENT_STORAGE_BACKEND` | Document storage backend (`local`) | Optional (default `local`) | Only `local` is implemented |
| `S5_DOCUMENT_STORAGE_PATH` | Root directory for stored PDFs | Optional (default `./var/documents`) | Must be persistent storage in production |
| `S5_OCR_ENABLED` / `S5_OCR_TIMEOUT_SECONDS` | Conditional RapidOCR toggle & timeout | Optional (`true`, `15.0`) | Runs in isolated subprocess |

### Frontend (`frontend/src/config/env.ts`)

| Variable | Purpose | Requirement | Notes |
| :--- | :--- | :--- | :--- |
| `VITE_API_BASE_URL` | Backend `/api/v1` URL baked into Vite build | **Required for separate-origin production** | Defaults to `/api/v1` (uses Vite proxy locally) |

> **Configuration Note:** `.env.example` contains legacy names (`S5_CORS_ORIGINS`, `S5_AUTH_SIGNING_PRIVATE_KEY`, `S5_AUTH_TOKEN_TTL_SECONDS`, `S5_LLM_MAX_RETRIES`, `S5_EXECUTION_MODE`) that are ignored by `Settings` (`extra="ignore"`). Use the exact `Settings` names listed above.

---

## Database and Document Storage

- **PostgreSQL + SQLAlchemy + Alembic**: PostgreSQL is the primary store for all domain entities, user credentials/sessions, revoked JWT JTIs (`revoked_access_tokens`), LangGraph checkpoints (`workflow_checkpoints`), and audit events (`audit_events`). Schema evolution is managed via 16 Alembic migrations in `backend/alembic/versions/`.
- **Tenant Isolation**: Every domain row carries `tenant_id` filtered at the repository/service layer (`TenantScopedRepository` and explicit `WHERE tenant_id = ...`). PostgreSQL Row-Level Security (RLS) is not currently enabled.
- **Document Storage**: Uploaded PDF bytes are currently stored **on the local filesystem** (`LocalDocumentStorage` under `S5_DOCUMENT_STORAGE_PATH`, defaulting to `./var/documents/{tenant_id}/{document_id}.pdf`), while PostgreSQL stores metadata (`documents`, `extraction_jobs`) and extracted per-page text (`document_pages`). S3-compatible object storage is not implemented yet.

---

## Security Architecture

- **Authentication & Sessions**: Passwords are hashed with Argon2id (`argon2-cffi`). Access JWTs carry `sub`, `tenant_id`, `iss`, `aud`, `exp`, `iat`, `token_type="access"`, and mandatory `jti`, and remain in frontend memory only. Refresh tokens are opaque high-entropy secrets stored as SHA-256 digests in `user_sessions` and delivered in `HttpOnly` cookies with atomic rotation, family revocation on replay, `Origin` checks, and double-submit `X-CSRF-Token` validation.
- **Authorization & Governance**: AI agents never hold payment/vendor keys and cannot approve or execute financial actions. Deterministic Python evaluates policies; `STEP_UP` decisions require human approval bound to a canonical SHA-256 `payload_hash` with self-approval blocked; approved actions receive single-use Ed25519 tokens redeemed atomically before `ExecutionGatewayService` runs.
- **Verification & Audit**: `VerificationService` separates execution status from independent read-back verification (`VERIFIED`, `MISMATCH`, `INCONCLUSIVE`, `FAILED`). `audit_events` enforces per-tenant `SELECT ... FOR UPDATE` SHA-256 hash chaining and a PostgreSQL `BEFORE UPDATE OR DELETE` immutability trigger.

For deeper threat-model details, see [docs/SECURITY_ARCHITECTURE.md](docs/SECURITY_ARCHITECTURE.md) and [AGENTS.md](AGENTS.md).

---

## Testing and Quality

### Backend (`backend/`)

```powershell
# Unit & PostgreSQL integration suite (requires TEST_DATABASE_URL ending in *_test)
.\.venv\Scripts\python.exe -m pytest -v -m "not ocr_integration"

# Lint & strict type checking
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m mypy app

# Migration round-trip check
.\.venv\Scripts\python.exe -m alembic downgrade -1
.\.venv\Scripts\python.exe -m alembic upgrade head
```

*Known test caveat:* `ocr_integration` tests are deselected by `-m "not ocr_integration"` because they require live RapidOCR ONNX inference. On Windows, `test_rapidocr_engine_handles_timeout_recovery_and_engine_error` can intermittently hit its `5.0s` subprocess spawn timeout under load.

### Frontend (`frontend/`)

```powershell
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

---

## Deployment Architecture (Planned)

S5-Labs is **not yet deployed** to production. The intended initial deployment topology is:

| Component | Planned Platform | Current Status |
| :--- | :--- | :--- |
| Public website & frontend app | Railway | Static Vite build ready; `frontend/Dockerfile` currently targets dev server |
| FastAPI backend | Railway | ASGI app ready; `backend/Dockerfile` currently targets `--reload` dev server |
| Primary database | Railway PostgreSQL | Compatible as-is; requires `DATABASE_URL` & `alembic upgrade head` |
| AI provider (obligation extraction) | OpenAI or Google Gemini | `OpenAICompatibleLLMProvider` implemented; no API key configured; no native Gemini client |
| Document storage | S3-compatible object storage (when required) | Only `LocalDocumentStorage` implemented (requires Railway Volume or S3 adapter) |

**Required before first production deployment:**
- Production non-reload container commands for `backend/Dockerfile` and static serving for `frontend/Dockerfile`.
- Production secrets (`JWT_SECRET_KEY`, `S5_ED25519_PRIVATE_KEY_PEM`), `APP_ENV=production`, `AUTH_COOKIE_SECURE=true`, `CORS_ALLOW_ORIGINS`, and `VITE_API_BASE_URL`.
- Initial `alembic upgrade head` execution and tenant/admin user bootstrap.
- Persistent storage (Railway Volume or S3 adapter) for uploaded PDFs, automated PostgreSQL backups, and edge/gateway rate limiting if running multiple backend workers (since `LoginRateLimiter` is process-local).

---

## Current Project Status and Limitations

- **Completed in repository**: Full-stack modular monolith across Phases 1–12 (public website, Auth/Sessions, PDF/OCR ingestion, spend/usage reconciliation, policy compiler & decision engine, approvals, Ed25519 authorization, execution gateway, verification, audit ledger, and LangGraph orchestration).
- **Configured/Mocked limitations**:
  - **Execution adapters**: Only `DeterministicMockAdapter` exists; live SaaS/payment execution is not connected.
  - **LLM reasoning**: All 5 LangGraph agents run deterministic Python; only contract obligation extraction invokes `OpenAICompatibleLLMProvider`, and `S5_LLM_PROVIDER` defaults to `disabled`.
  - **Multi-action workflows**: `evaluate_policy_node` evaluates only `state.proposed_actions[0]`.
  - **Synchronous workflows & OCR**: Workflow runs and PDF/OCR extraction execute synchronously within HTTP requests.

---

## Roadmap

- Configure and validate an external LLM provider (`S5_LLM_PROVIDER=openai_compatible` or native Gemini provider) for contract obligation extraction.
- Harden production Dockerfiles, environment variables, HTTPS cookie settings, and Railway + PostgreSQL deployment.
- Mount persistent document storage or implement an S3-compatible `DocumentStorage` backend.
- Add real external SaaS/vendor `ExecutionAdapter` implementations behind `ExecutionGatewayService`.
- Move long-running workflows/OCR to background workers and evaluate all proposed actions in multi-agent runs.

---

## Contributing and License

- See [CONTRIBUTING.md](CONTRIBUTING.md) for branching, conventional commit, code quality, and security review rules, and [SECURITY.md](SECURITY.md) for vulnerability reporting.
- Additional specifications live in [ARCHITECTURE.md](ARCHITECTURE.md), [docs/API_DESIGN.md](docs/API_DESIGN.md), [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md), and [docs/AGENT_ORCHESTRATION.md](docs/AGENT_ORCHESTRATION.md).
- Licensed under the **Apache License 2.0** — see [LICENSE](LICENSE).
