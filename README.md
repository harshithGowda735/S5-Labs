# S5 — Contract-Aware Autonomous Financial Control Platform

[![Phase](https://img.shields.io/badge/phase-0%20Architecture%20%26%20Foundation-blue)](#roadmap)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![Security Policy](https://img.shields.io/badge/security-SECURITY.md-red)](SECURITY.md)

**S5** is a contract-aware autonomous financial control platform that converts vendor agreements into executable policies, monitors SaaS spending and usage, tracks renewal and SLA obligations, and governs AI-driven actions through deterministic policies, risk-adaptive authorization, human approvals, independent verification, and tamper-evident audit trails.

> **Core Engineering Principle:**  
> **AI proposes. Deterministic policies decide. Authorization controls. Execution acts. Verification proves.**

> [!NOTE]
> **Project Status:** S5 is currently in **Phase 0 (Architecture & Foundation)**. This repository contains the complete engineering architecture, specifications, module ownership boundaries, and implementation roadmap. Application code implementation begins in **Phase 1**. See [docs/PROJECT_ASSESSMENT.md](docs/PROJECT_ASSESSMENT.md) for the exact status of every component.

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Why Disconnected Systems Fail](#why-disconnected-systems-fail)
3. [Product Vision](#product-vision)
4. [Core Capabilities](#core-capabilities)
5. [Architecture Overview](#architecture-overview)
6. [Multi-Agent Architecture](#multi-agent-architecture)
7. [Security Model](#security-model)
8. [Technology Stack](#technology-stack)
9. [Main Workflows](#main-workflows)
10. [Installation & Setup Status](#installation--setup-status)
11. [Environment Variables](#environment-variables)
12. [API Documentation Status](#api-documentation-status)
13. [Testing Instructions](#testing-instructions)
14. [Roadmap](#roadmap)
15. [Contributing](#contributing)
16. [Security Vulnerability Reporting](#security-vulnerability-reporting)
17. [License](#license)
18. [Acknowledgements](#acknowledgements)

---

## Problem Statement

Modern enterprises manage hundreds of SaaS subscriptions, Master Service Agreements (MSAs), Order Forms, invoices, and SLAs across disconnected tools. Critical financial and legal obligations—such as 60-day non-renewal notice windows, minimum seat commitments, tiered pricing rules, and SLA credit formulas—sit buried inside static PDFs while spending, seat utilization, and vendor payments happen elsewhere.

When organizations attempt to automate vendor management with general-purpose AI agents, they introduce an unacceptable risk: **unbounded autonomous agents holding payment or vendor credentials without deterministic policy enforcement, cryptographic authorization, or independent verification.**

---

## Why Disconnected Systems Fail

| Operational Gap | Real-World Consequence |
| :--- | :--- |
| **Contracts isolated from billing** | Invoices are paid without verifying against contracted rates, caps, or payment schedules. |
| **Usage isolated from contract floors** | IT/FinOps teams attempt to downgrade seats below contractual minimum commitments, causing breach or failed renewals. |
| **Renewals tracked in spreadsheets** | Missed notice deadlines trigger unwanted multi-year auto-renewals. |
| **SLA telemetry isolated from credit clauses** | Outages occur, but eligible service credits go unclaimed because claim windows and contract-specific formulas are missed. |
| **Unrestricted AI automation** | Prompt injection or hallucinated outputs could trigger unauthorized payments, premature terminations, or unverified state changes. |

---

## Product Vision

S5 unifies **contract intelligence**, **financial & usage telemetry**, **deterministic policy enforcement**, and **cryptographically scoped execution** into a single modular, auditable platform:

- **Contracts become live, versioned policies**—always anchored to source clauses and page numbers, never silently activated by an LLM.
- **Specialized AI agents** handle unstructured extraction, classification, and synthesis—never financial math or final authorization.
- **Every external action** passes through a deterministic Policy Engine, Risk-Adaptive Authorization (with payload-bound human approval when required), a credential-isolated Execution Gateway, Independent Verification, and a hash-chained Audit Ledger.

---

## Core Capabilities

1. **Contract Intelligence & Obligation Extraction**: Parse PDF/text agreements, extract clauses with page-level evidence, and route low-confidence items for human review.
2. **Contract-to-Policy Compilation**: Deterministically compile validated obligations (e.g., `MINIMUM_SEAT_COMMITMENT`, `RENEWAL_NOTICE_WINDOW`, `SLA_CREDIT_FORMULA`) into versioned executable policies.
3. **SaaS License & Usage Reconciliation**: Distinguish purchased, assigned, active, dormant, committed, and safely removable seats.
4. **Vendor Spending & Invoice Intelligence**: Match invoices to contracts, detect duplicates via normalized fingerprints, and flag spending anomalies.
5. **Renewal & Contractual Deadline Monitoring**: Time-zone-aware notice deadline tracking, risk scoring, and gated non-renewal notice preparation.
6. **SLA Breach Detection & Credit Recovery**: Evaluate uptime/incident telemetry against contract-specific formulas and exclusion windows.
7. **Risk-Adaptive Authorization**: Classify actions by risk tier and issue short-lived, single-use, payload-bound Ed25519 authorization tokens.
8. **Human-in-the-Loop Approval Workflows**: Bind human approvals cryptographically to exact SHA-256 action payloads.
9. **Controlled Execution Gateway**: Isolate all external side effects (mocked for MVP) behind idempotent, authorization-verifying adapters.
10. **Independent Execution Verification**: Read back external state independently rather than trusting execution responses.
11. **Evidence Graph & Tamper-Evident Audit Ledger**: Trace every action from original contract clause to final verification in a hash-chained audit log.

---

## Architecture Overview

S5 is designed as a **modular monolith** backed by PostgreSQL, organized into five logical layers:

```mermaid
flowchart TB
    subgraph L1["Layer 1: Data Ingestion"]
        ING["Ingestion Adapters<br/>(Contracts, Invoices, ERP, SSO, SLA Telemetry)"]
    end

    subgraph L2["Layer 2: Intelligence & Orchestration"]
        ORCH["Centralized Workflow Orchestrator"]
        AG["Specialized AI Agents<br/>(Contract, Spend, Usage, Renewal, SLA, Verification)"]
        ORCH <--> AG
    end

    subgraph L3["Layer 3: Policy & Compilation"]
        COMP["Contract-to-Policy Compiler"]
        POL["Deterministic Policy Engine<br/>(ALLOW | STEP_UP | RETRIEVE_MORE | BLOCK)"]
        COMP --> POL
    end

    subgraph L4["Layer 4: Authorization & Execution"]
        AUTH["Authorization Service<br/>(Human Approval + Ed25519 Single-Use Tokens)"]
        GW["Execution Gateway<br/>(Idempotent Adapters: Payment, Seats, Notice, SLA)"]
        AUTH --> GW
    end

    subgraph L5["Layer 5: Verification & Audit"]
        VER["Independent Verification Service"]
        AUD["Evidence Graph & Hash-Chained Audit Ledger"]
    end

    ING --> ORCH
    ORCH --> COMP
    ORCH --> POL
    POL --> AUTH
    GW --> VER
    ORCH --> AUD
    POL --> AUD
    AUTH --> AUD
    GW --> AUD
    VER --> AUD
```

For full architectural specifications, see [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md).

---

## Multi-Agent Architecture

S5 **strictly prohibits** uncontrolled agent-to-agent swarms. A centralized **Workflow Orchestrator** coordinates six bounded agents that return Pydantic-validated structured outputs (`AgentResult`):

| Agent | Responsibility | Never Permitted To | Spec |
| :--- | :--- | :--- | :--- |
| **Contract Agent** | Extract clauses, dates, seats, SLA formulas with page references | Activate policies or authorize payments | [CONTRACT_AGENT.md](docs/agents/CONTRACT_AGENT.md) |
| **Spend Agent** | Reconcile invoices/ERP spend, detect duplicates & anomalies | Execute payments or override budgets | [SPEND_AGENT.md](docs/agents/SPEND_AGENT.md) |
| **Usage Agent** | Reconcile SSO/license telemetry, identify dormant seats | Recommend reductions below minimum commitments | [USAGE_AGENT.md](docs/agents/USAGE_AGENT.md) |
| **Renewal Agent** | Track notice windows, score renewal risk, draft notices | Send legal notices without authorization | [RENEWAL_AGENT.md](docs/agents/RENEWAL_AGENT.md) |
| **SLA Agent** | Evaluate uptime against contract formulas & exclusions | Hardcode universal credit formulas or submit unapproved claims | [SLA_AGENT.md](docs/agents/SLA_AGENT.md) |
| **Verification Agent** | Independently read back & verify executed state changes | Trust execution responses without read-back | [VERIFICATION_AGENT.md](docs/agents/VERIFICATION_AGENT.md) |

See [docs/AGENT_ORCHESTRATION.md](docs/AGENT_ORCHESTRATION.md) for the full orchestration contract.

---

## Security Model

S5 treats all external documents, telemetry, and LLM outputs as **untrusted inputs**:

- **Zero Direct Credentials**: Agents never hold payment, banking, or vendor admin credentials.
- **Deterministic Gatekeeping**: Only the Deterministic Policy Engine (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`) can permit an action to proceed. Hard contractual blocks cannot be overridden by approvals.
- **Payload-Bound Approvals & Tokens**: Every sensitive action is canonicalized and hashed (`SHA-256`). Human approvals and short-lived, single-use `Ed25519` authorization tokens are bound to that exact hash—any post-approval mutation invalidates the token.
- **Replay & Duplicate Protection**: Atomic database-backed token redemption and idempotency keys prevent replay and double-execution.
- **Tenant Isolation**: Every table, query, workflow, and audit entry is strictly scoped by `tenant_id`.
- **Tamper-Evident Audit**: Hash-chained audit events link every decision to its evidence graph.

See [SECURITY.md](SECURITY.md) and [docs/SECURITY_ARCHITECTURE.md](docs/SECURITY_ARCHITECTURE.md).

---

## Technology Stack

| Layer | Official Selected Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend** | React, TypeScript, Vite | Independent control plane UI (Approval Center, Contract & Evidence Explorers) |
| **Backend** | Python 3.12+, FastAPI, Pydantic, SQLAlchemy, Alembic | Modular monolith API, schema validation, ORM, migrations |
| **Database** | PostgreSQL | Primary persistence layer, tenant isolation, transactional outbox, audit ledger |
| **Containerization** | Docker, Docker Compose | Reproducible local development (Frontend, Backend, PostgreSQL + named volume) |
| **AI & Document Processing** | LLM provider abstraction, Structured agent outputs, PyMuPDF | PDF parsing, clause extraction, classification, brief drafting |
| **Optional (Deferred)** | `pgvector` (ADR-003), separate worker container | Enabled only when semantic retrieval or background throughput justifies it |
| **Testing & Quality** | Pytest, HTTPX, Ruff, Mypy, Playwright | Unit, integration, API, static analysis, and E2E verification |
| **Security** | `cryptography` (Ed25519), `hashlib` (SHA-256) | Payload hashing, scoped single-use tokens, audit hash chaining |

---

## Main Workflows

1. **Contract Ingestion & Policy Compilation**: Upload PDF → Extract clauses with page evidence → Human validation → Compile versioned policy → Activate.
2. **Usage Reconciliation**: Ingest SSO + license data → Compute active/dormant seats → Enforce `MINIMUM_SEAT_COMMITMENT` → Propose safe seat reduction → Policy/Approval → Execute & Verify.
3. **Vendor Renewal & Payment**: Monitor notice deadline → Evaluate spend & usage → Prepare renewal brief → Policy Engine (`STEP_UP`) → Human approval → Scoped Ed25519 token → Mock Payment Gateway → Independent Verification → Audit Ledger.
4. **SLA Credit Recovery**: Ingest uptime/incident logs → Apply contract-specific exclusions & credit formula → Generate claim → Approval & Execution → Verify & Audit.

---

## Installation & Setup Status

> [!IMPORTANT]
> **Application code is not yet implemented.** S5 is in Phase 0 (Architecture & Foundation). Docker definitions (`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`) are ready, while backend (`backend/app/`) and frontend (`frontend/src/`) application files will be scaffolded in **Phase 1** and **Phase 9**.

Once Phase 1+ application files are added, local development uses **Docker Compose** (see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for exact commands and Alembic migration steps):
- `postgres` (PostgreSQL 16 with persistent named volume `s5_postgres_data`)
- `backend` (Python 3.12+ / FastAPI)
- `frontend` (React / TypeScript / Vite)

---

## Environment Variables

A documented template is provided in [.env.example](.env.example). Never commit real `.env` files or secrets to the repository.

---

## API Documentation Status

The REST API contract (`/api/v1/*`) is fully specified in [docs/API_DESIGN.md](docs/API_DESIGN.md). Endpoints are currently **proposed** and will be implemented starting in Phase 1.

---

## Testing Instructions

The comprehensive testing strategy (unit, integration, security/tamper tests, and Playwright E2E) is documented in [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md). Test suites will be added alongside Phase 1+ modules.

---

## Roadmap

S5 is structured across **11 phases (Phase 0 through Phase 10)**. See [ROADMAP.md](ROADMAP.md), [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md), and [docs/DEVELOPMENT_TRACKER.md](docs/DEVELOPMENT_TRACKER.md).

---

## Contributing

We welcome contributors! Please read:
- [CONTRIBUTING.md](CONTRIBUTING.md) — Git workflow, branching, conventional commits, and PR requirements.
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) — Community standards.
- [docs/modules/](docs/modules/) — Module-specific `README.md` and `CONTRIBUTING.md` ownership guides.

---

## Security Vulnerability Reporting

Please **do not** open public GitHub issues for security vulnerabilities. Follow the responsible disclosure process in [SECURITY.md](SECURITY.md).

---

## License

Licensed under the **Apache License, Version 2.0**. See [LICENSE](LICENSE) for full text.

---

## Acknowledgements

S5's authorization and deterministic gatekeeping model draws inspiration from financial-grade authorization patterns, capability-based security, and contract-first software engineering.
