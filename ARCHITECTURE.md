# S5 Platform Architecture

This document provides the top-level architectural blueprint for **S5**, a Contract-Aware Autonomous Financial Control Platform. Detailed specifications live in [`docs/`](docs/).

---

## 1. Architectural Philosophy

S5 is built on five non-negotiable engineering principles:

1. **AI proposes; deterministic code decides.** LLMs are used strictly for unstructured extraction, classification, and summarization. Financial arithmetic, deadline calculations, policy evaluation, and authorization are 100% deterministic.
2. **Modular Monolith First.** S5 starts as a cleanly bounded modular monolith backed by a single PostgreSQL database and a transactional outbox. Frontend (`frontend/`) and Backend (`backend/`) are independently organized. Microservices, Kafka, Redis, and Kubernetes are explicitly avoided in the MVP.
3. **Repository & Backend Layout.**
   ```text
   S5/
   ├── frontend/
   │   ├── src/
   │   ├── public/
   │   └── Dockerfile
   ├── backend/
   │   ├── app/
   │   │   ├── agents/
   │   │   ├── api/
   │   │   ├── orchestration/
   │   │   ├── modules/
   │   │   ├── core/
   │   │   ├── database/
   │   │   └── main.py
   │   ├── tests/
   │   └── Dockerfile
   ├── docs/
   ├── docker-compose.yml
   ├── .env.example
   └── README.md
   ```
   Database access MUST remain behind module-specific repositories or service interfaces; agents must never access unrestricted database or execution credentials.
3. **Separation of Concerns Across Trust Boundaries.**
   - **Agents** analyze and propose.
   - **Policy Engine** evaluates rules (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).
   - **Authorization Service** binds human approvals and issues single-use `Ed25519` tokens.
   - **Execution Gateway** holds adapter interfaces and executes approved payloads.
   - **Verification Service** independently reads back state to prove execution.
4. **Evidence-First Traceability.** Every automated recommendation, policy, approval, and execution must trace back to a specific contract clause, page number, or telemetry record.
5. **Tenant Isolation by Default.** Every entity, query, workflow, and audit event is scoped to `tenant_id`.

---

## 2. Logical Layers & Module Map

| Layer | Module | Primary Responsibility | Spec |
| :--- | :--- | :--- | :--- |
| **1. Ingestion** | `ingestion` | Parse, validate, normalize, deduplicate, and store incoming contracts, invoices, ERP, SSO, and SLA data | [docs/modules/ingestion/](docs/modules/ingestion/README.md) |
| **2. Intelligence** | `orchestration` | **LangGraph** workflow graph: typed state, conditional routing, PostgreSQL checkpoints, human-in-the-loop pause/resume | [docs/AGENT_ORCHESTRATION.md](docs/AGENT_ORCHESTRATION.md) |
| **2. Intelligence** | `contract-intelligence` | Extract clauses, obligations, dates, commitments, and SLA formulas with page-level evidence | [docs/modules/contract-intelligence/](docs/modules/contract-intelligence/README.md) |
| **2. Intelligence** | `usage-reconciliation` | Reconcile SSO/license telemetry, classify dormancy, enforce seat floors | [docs/modules/usage-reconciliation/](docs/modules/usage-reconciliation/README.md) |
| **2. Intelligence** | `spend-intelligence` | Match invoices to contracts, detect duplicates and spending anomalies | [docs/modules/spend-intelligence/](docs/modules/spend-intelligence/README.md) |
| **2. Intelligence** | `renewal-management` | Compute notice deadlines, score renewal risk, draft non-renewal notices | [docs/modules/renewal-management/](docs/modules/renewal-management/README.md) |
| **2. Intelligence** | `sla-recovery` | Aggregate uptime, apply contract exclusions & formulas, prepare credit claims | [docs/modules/sla-recovery/](docs/modules/sla-recovery/README.md) |
| **3. Policy** | `policy-engine` | Compile validated obligations into versioned policies; evaluate actions deterministically | [docs/modules/policy-engine/](docs/modules/policy-engine/README.md) |
| **4. Control** | `authorization` | Risk classification, payload-bound human approvals, SHA-256 + Ed25519 single-use tokens | [docs/modules/authorization/](docs/modules/authorization/README.md) |
| **4. Execution** | `execution-gateway` | Idempotent external adapters (mocked for MVP: payment, seats, email/notice, SLA, vendor) | [docs/modules/execution-gateway/](docs/modules/execution-gateway/README.md) |
| **5. Assurance** | `verification` | Independent read-back verification of executed actions | [docs/modules/verification/](docs/modules/verification/README.md) |
| **5. Assurance** | `audit-ledger` | Hash-chained tamper-evident audit log and end-to-end evidence graph | [docs/modules/audit-ledger/](docs/modules/audit-ledger/README.md) |

---

## 3. Core Data & Control Flow

```mermaid
sequenceDiagram
    autonumber
    participant U as User / Scheduler
    participant O as Orchestrator
    participant A as Specialized Agent
    participant P as Policy Engine
    participant H as Human Approver
    participant Z as Authorization Service
    participant G as Execution Gateway
    participant V as Verification Service
    participant L as Audit Ledger

    U->>O: Trigger Workflow (e.g., Vendor Renewal)
    O->>A: Run bounded analysis task
    A-->>O: Structured AgentResult + Evidence Refs
    O->>P: Evaluate proposed action
    alt Hard constraint violated
        P-->>O: BLOCK
        O->>L: Record BLOCK event
    else Missing required evidence
        P-->>O: RETRIEVE_MORE
        O->>L: Record RETRIEVE_MORE event
    else Requires human approval
        P-->>O: STEP_UP (bound to SHA-256 payload hash)
        O->>H: Request approval for exact payload
        H-->>Z: Approve payload hash
        Z-->>O: Issue short-lived single-use Ed25519 token
        O->>G: Execute with token + idempotency key
        G->>G: Verify token, redeem atomically, execute adapter
        G-->>O: ExecutionResult
        O->>V: Request independent read-back verification
        V-->>O: VerificationResult (PROVEN / MISMATCH / FAILED)
        O->>L: Append hash-chained audit & evidence records
    else Low-risk & all checks pass
        P-->>O: ALLOW
        O->>Z: Issue scoped single-use Ed25519 token
        Z-->>O: Token
        O->>G: Execute with token + idempotency key
        G-->>O: ExecutionResult
        O->>V: Independent verification
        O->>L: Append hash-chained audit records
    end
```

---

## 4. Deep-Dive Documentation Index

- [System Design](docs/SYSTEM_DESIGN.md)
- [Architecture Decisions (ADRs)](docs/ARCHITECTURE_DECISIONS.md)
- [Data Flow](docs/DATA_FLOW.md)
- [Security Architecture](docs/SECURITY_ARCHITECTURE.md)
- [Agent Orchestration](docs/AGENT_ORCHESTRATION.md)
- [Database Design](docs/DATABASE_DESIGN.md)
- [API Design](docs/API_DESIGN.md)
- [Algorithms & Engineering Logic](docs/ALGORITHMS.md)
- [Testing Strategy](docs/TESTING_STRATEGY.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Observability](docs/OBSERVABILITY.md)
- [Glossary](docs/GLOSSARY.md)
