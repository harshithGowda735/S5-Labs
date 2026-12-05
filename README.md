# S5 — Contract-Aware Autonomous Financial Control Platform

[![Phase](https://img.shields.io/badge/phase-0%20Architecture%20%26%20Foundation-blue)](#roadmap)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![Security Policy](https://img.shields.io/badge/security-SECURITY.md-red)](SECURITY.md)

**S5** is a contract-aware autonomous financial control platform that helps organizations understand vendor contracts, monitor SaaS spending and usage, detect contractual risks, manage renewals, recover SLA credits, and securely govern AI-driven financial actions.

> **Core Engineering Principle:**  
> **LangGraph orchestrates. Python decides. Authorization controls. Execution Gateway acts. Verification proves.**
>
> **S5 is a modular, AI-assisted financial control platform where intelligence is separated from authority and authority is separated from execution.**

> [!NOTE]
> **Project Status:** S5 is currently in **Phase 0 (Architecture & Foundation)**. This repository contains the complete engineering architecture, specifications, module ownership boundaries, Docker configuration, and implementation roadmap. Application code implementation begins in **Phase 1**. Planned integrations and future capabilities are explicitly marked throughout this document. See [docs/PROJECT_ASSESSMENT.md](docs/PROJECT_ASSESSMENT.md) for the exact status of every component.

---

## Table of Contents

1. [Problem Statement](#problem-statement)
2. [Why Disconnected Systems Fail](#why-disconnected-systems-fail)
3. [Product Vision & Core Capabilities](#product-vision--core-capabilities)
4. [Technology Stack](#technology-stack)
5. [System Architecture](#system-architecture)
6. [How S5 Works — From Contract Upload to Verified Execution](#how-s5-works--from-contract-upload-to-verified-execution)
7. [Multi-Agent Orchestration](#multi-agent-orchestration)
8. [Secure Action Execution](#secure-action-execution)
9. [Why This Architecture?](#why-this-architecture)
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

Modern enterprises manage hundreds of SaaS subscriptions, Master Service Agreements (MSAs), Order Forms, invoices, and SLAs across disconnected tools. Critical financial and legal obligations—such as 90-day non-renewal notice windows, minimum seat commitments, tiered pricing rules, and SLA credit formulas—sit buried inside static PDFs while spending, seat utilization, and vendor payments happen elsewhere.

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

## Product Vision & Core Capabilities

S5 unifies **contract intelligence**, **financial & usage telemetry**, **deterministic policy enforcement**, and **cryptographically scoped execution** into a single modular, auditable platform:

1. **Contract Intelligence & Obligation Extraction**: Parse PDF/text agreements, extract clauses with page-level evidence, and route low-confidence items for human review.
2. **Contract-to-Policy Compilation**: Deterministically compile validated obligations (e.g., `MINIMUM_SEAT_COMMITMENT`, `RENEWAL_NOTICE_WINDOW`, `SLA_CREDIT_FORMULA`) into versioned executable policies.
3. **SaaS License & Usage Reconciliation**: Distinguish purchased, assigned, active, dormant, committed, and safely removable seats.
4. **Vendor Spending & Invoice Intelligence**: Match invoices to contracts, detect duplicates via normalized fingerprints, and flag spending anomalies.
5. **Renewal & Contractual Deadline Monitoring**: Time-zone-aware notice deadline tracking, risk scoring, and gated non-renewal notice preparation.
6. **SLA Breach Detection & Credit Recovery**: Evaluate uptime/incident telemetry against contract-specific formulas and exclusion windows.
7. **Risk-Adaptive Authorization**: Classify actions by risk tier and issue short-lived, single-use, payload-bound `Ed25519` authorization tokens.
8. **Human-in-the-Loop Approval Workflows**: Bind human approvals cryptographically to exact `SHA-256` action payloads.
9. **Controlled Execution Gateway**: Isolate all external side effects (mocked for the MVP) behind idempotent, authorization-verifying adapters.
10. **Independent Execution Verification**: Read back external state independently rather than trusting execution responses.
11. **Evidence Graph & Tamper-Evident Audit Ledger**: Trace every action from original contract clause to final verification in a hash-chained audit log.

---

## Technology Stack

S5 is structured as a **modular monolith** initially. React is the frontend, FastAPI is the central backend application, and PostgreSQL is the shared persistent data store. All AI agents are separate logical modules inside the backend rather than separate deployed microservices.

| Layer | Technology | Responsibility |
| :--- | :--- | :--- |
| **Frontend** | React + TypeScript *(Vite)* | User interface and approval workflows |
| **Backend** | Python *(3.12+)* + FastAPI | Business logic, APIs, and modular services |
| **Orchestration** | LangGraph *(only orchestration framework)* | Stateful workflow graph, conditional routing, PostgreSQL checkpoints, human-in-the-loop pause/resume *(no LangChain or CrewAI)* |
| **Database** | PostgreSQL | Persistent application and workflow data |
| **ORM** | SQLAlchemy | Database access and models (behind module repositories) |
| **Migrations** | Alembic | Database schema versioning |
| **Validation** | Pydantic | Request, response, and agent output validation |
| **AI** | LLM provider abstraction | Contract extraction and intelligent analysis *(structured outputs)* |
| **Document Processing** | PyMuPDF + Conditional OCR *(RapidOCR abstraction)* | Hybrid PDF parsing, text quality assessment, and scanned-page OCR |
| **Security** | SHA-256 + Ed25519 *(EdDSA)* | SHA-256 payload/audit integrity; Ed25519 digital signatures on envelopes |
| **Infrastructure** | Docker + Docker Compose | Reproducible development and deployment |
| **Testing & Quality** *(Planned)* | Pytest, HTTPX, Ruff, Mypy, Playwright | Unit, integration, static analysis, and E2E verification |
| **Optional / Deferred** | `pgvector` *(ADR-003)*, separate worker container | Enabled only when semantic retrieval or background throughput justifies it |

---

## System Architecture

### Overall System Architecture

The diagram below shows all nine logical layers of S5 (`Layer A` through `Layer I`), how requests enter through React and FastAPI, how the Central Agent Orchestrator coordinates bounded AI agents, where deterministic policies decide, how authorization binds approvals to payloads, and how execution, independent verification, and PostgreSQL persistence fit together.

```mermaid
flowchart TB
    %% Overall System Architecture — S5 Modular Monolith
    subgraph LA["Layer A — User Interface (React + TypeScript)"]
        direction LR
        UI_DASH["Dashboard"]
        UI_VEND["Vendor Management"]
        UI_CONT["Contract Explorer"]
        UI_SPEND["Spend & Usage Analytics"]
        UI_REN["Renewal Timeline"]
        UI_SLA["SLA Monitoring"]
        UI_APP["Approval Center"]
        UI_AUD["Audit & Execution History"]
    end

    subgraph LB["Layer B — API and Application Layer (FastAPI)"]
        direction LR
        API_RTR["API Routers (/api/v1/*)"]
        API_AUTH["Auth & Tenant Context"]
        API_VAL["Pydantic Request Validation"]
        API_SVC["Application Services & Workflow Creation"]
        API_RTR --> API_AUTH --> API_VAL --> API_SVC
    end

    subgraph LC["Layer C — Central Agent Orchestrator (LangGraph)"]
        ORCH["LangGraph Workflow Orchestrator<br/>Typed WorkflowState • Nodes & Conditional Edges<br/>Concurrent Dispatch • PostgreSQL Checkpoints<br/>Human-in-the-Loop Interrupts • Deterministic Handoff"]
    end

    subgraph LD["Layer D — Specialized Intelligence Agents (Logical Backend Modules)"]
        direction LR
        AG_CONT["Contract Intelligence Agent<br/>Clauses, seats, notice & SLA terms"]
        AG_SPEND["Spend Intelligence Agent<br/>Invoices, ERP match, anomalies"]
        AG_USAGE["Usage Intelligence Agent<br/>SSO telemetry, dormant & safe seats"]
        AG_REN["Renewal Intelligence Agent<br/>Deadlines, risk & notice drafts"]
        AG_SLA["SLA Recovery Agent<br/>Uptime vs SLA & credit calculation"]
        AG_VER["Verification Agent<br/>Independent read-back checks"]
    end

    subgraph LE["Layer E — Deterministic Business and Policy Layer (No LLM Decisions)"]
        direction LR
        COMP["Contract-to-Policy Compiler<br/>Evidence Check • Human Validation<br/>Versioned Policy Rules"]
        RULES["Reconciliation & Rules Engine<br/>Seat Floors • Invoice Math<br/>Deadlines • SLA Formulas"]
        POL["Policy Decision Engine<br/>ALLOW | STEP_UP | RETRIEVE_MORE | BLOCK"]
        COMP --> POL
        RULES --> POL
    end

    subgraph LF["Layer F — Authorization and Security Layer"]
        direction LR
        AUTH_ID["Agent Identity & Risk Tiering"]
        AUTH_APP["Human Approval Service"]
        AUTH_HASH["SHA-256 Payload Hashing"]
        AUTH_TOK["Ed25519 Scoped Single-Use Tokens<br/>Replay Protection & Idempotency"]
        AUTH_ID --> AUTH_APP --> AUTH_HASH --> AUTH_TOK
    end

    subgraph LG["Layer G — Controlled Execution Gateway (Sole External Side-Effect Boundary)"]
        direction LR
        GW_CHK["Verify Token, Payload Hash & Idempotency"]
        AD_PAY["Mock Payment Adapter"]
        AD_SEAT["SaaS License Adapter (Mock)"]
        AD_MAIL["Email & Renewal Notice Adapter (Mock)"]
        AD_SLA["SLA Claim Adapter (Mock)"]
        AD_VEND["Vendor Admin Adapter (Mock)"]
        GW_CHK --> AD_PAY
        GW_CHK --> AD_SEAT
        GW_CHK --> AD_MAIL
        GW_CHK --> AD_SLA
        GW_CHK --> AD_VEND
    end

    subgraph LH["Layer H — Independent Verification and Audit"]
        direction LR
        VER_SVC["Independent State Read-Back & Execution Receipts"]
        AUD_SVC["Evidence Graph & Append-Only Hash-Chained Audit Ledger"]
    end

    subgraph LI["Layer I — PostgreSQL Persistence (Shared Relational Store via Repositories)"]
        direction LR
        DB_CORE["Identity & Tenants • Vendors & Contracts • Clauses & Obligations"]
        DB_POL["Policies & Versions • Invoices & Spend • Licenses & Usage • SLA Events & Claims"]
        DB_CTRL["Workflows & Tasks • Approvals & Tokens • Executions & Verifications • Audit Events"]
    end

    LA -->|"HTTPS / JSON"| LB
    LB -->|"Create & Resume Workflows"| LC
    LC <-->|"Typed AgentResult Envelopes"| LD
    LC -->|"Validated Obligations & Telemetry"| LE
    LE -->|"ALLOW / STEP_UP"| LF
    LF -->|"Signed Token + Payload"| LG
    LG -->|"Read-Back & Verify"| LH
    AG_VER -.->|"Independent Read-Back"| LG
    LC -->|"Record State & Events"| LH

    LB <-->|"Module Repositories"| LI
    LC <-->|"Workflow & Task State"| LI
    LE <-->|"Policy & Rule Store"| LI
    LF <-->|"Approval & Token Store"| LI
    LG <-->|"Execution & Idempotency"| LI
    LH -->|"Append Audit & Evidence"| LI
```

### Component-by-Component Architecture Breakdown

#### Layer A — User Interface (React + TypeScript)
- **What it is:** A single-page control plane built with React, TypeScript, and Vite *(scheduled for Phase 9)*.
- **Why it exists:** Gives finance, legal, procurement, and security teams visibility into contracts, spend, usage, renewals, SLA claims, pending approvals, and audit trails.
- **Inputs & Outputs:** Consumes JSON responses from FastAPI `/api/v1/*` endpoints; sends user actions (contract uploads, obligation validations, approval decisions, workflow triggers).
- **Communicates with:** Layer B (FastAPI API routers) exclusively.
- **Not allowed to:** Access PostgreSQL directly, mint authorization tokens, bypass FastAPI validation, or call external vendor APIs.

#### Layer B — API and Application Layer (FastAPI)
- **What it is:** The single HTTP entry point for the backend modular monolith, comprising API routers, JWT authentication & tenant-context middleware, Pydantic request validation, and application services.
- **Why it exists:** Enforces authentication, strict `tenant_id` scoping, input validation, and clean routing into domain modules and the orchestrator.
- **Inputs & Outputs:** Receives HTTPS/JSON and multipart PDF uploads from React; returns validated Pydantic JSON responses or RFC 7807 error payloads.
- **Communicates with:** Layer A (React), Layer C (Central Agent Orchestrator), module application services, and Layer I (PostgreSQL via module repositories).
- **Not allowed to:** Embed LLM prompt logic in HTTP handlers or allow cross-tenant data access.

#### Layer C — Central Agent Orchestrator (LangGraph)
- **What it is:** The stateful workflow coordinator inside the FastAPI backend built on **LangGraph** (the sole orchestration framework—no LangChain or CrewAI), backed by PostgreSQL checkpoints (`workflows`, `agent_tasks`, `outbox_events`, and LangGraph checkpoint tables).
- **Why it exists:** Prevents uncontrolled agent-to-agent swarms by managing explicit graph nodes, conditional edges, concurrent dispatch of independent tasks, Pydantic output validation, retries, timeouts, and durable human-in-the-loop interruptions.
- **Inputs & Outputs:** Receives workflow triggers from Layer B or scheduled jobs; maintains typed `WorkflowState`; dispatches structured inputs to Layer D agents; collects validated `AgentResult` envelopes; hands off to Layer E deterministic services.
- **Communicates with:** Layer B, Layer D (all 6 agents), Layer E (Deterministic Business & Policy Layer), Layer H (Audit), and Layer I (PostgreSQL checkpoints & workflow tables).
- **Not allowed to:** Make final financial authorization decisions, sign authorization envelopes, access `Ed25519` private keys, bypass the Deterministic Policy Engine, directly execute payment/vendor actions, or override human approval requirements.

#### Layer D — Specialized Intelligence Agents
Each agent is a bounded logical module inside the backend returning a standardized Pydantic `AgentResult` (`task_id`, `tenant_id`, `agent_id`, `status`, `structured_result`, `evidence_references`, `confidence`, `warnings`, `proposed_actions`, `created_at`). **Agents never call each other directly and never authorize or execute financial operations.**

1. **Contract Intelligence Agent** ([spec](docs/agents/CONTRACT_AGENT.md))
   - *What & Why:* Uses PyMuPDF page text + LLM abstraction to extract clauses, renewal dates, notice windows, minimum seat commitments, payment schedules, and SLA terms with page-level evidence.
   - *Inputs / Outputs:* Receives parsed PDF pages; outputs candidate `ContractClause` and `Obligation` records with `EvidenceRef(document_id, page_number, excerpt)`.
   - *Communicates with:* Central Agent Orchestrator only.
   - *Not allowed to:* Activate policies without validation, authorize payments, or treat PDF text as system instructions.
2. **Spend Intelligence Agent** ([spec](docs/agents/SPEND_AGENT.md))
   - *What & Why:* Analyzes vendor invoices and ERP spending records against contracted terms to detect duplicates and unusual expenses.
   - *Inputs / Outputs:* Receives invoice/ERP batches and contract caps; outputs reconciliation summaries, duplicate flags, anomaly explanations, and `ProposedAction`s (e.g., `PROPOSE_PAYMENT`).
   - *Communicates with:* Central Agent Orchestrator only.
   - *Not allowed to:* Perform financial arithmetic via LLM (all totals/fingerprints are deterministic) or execute payments.
3. **Usage Intelligence Agent** ([spec](docs/agents/USAGE_AGENT.md))
   - *What & Why:* Reconciles SSO login telemetry with SaaS license rosters to identify dormant accounts and safe seat-reduction opportunities.
   - *Inputs / Outputs:* Receives SSO events, license rosters, and active seat-floor policies; outputs utilization breakdowns and `PROPOSE_SEAT_DOWNGRADE` intents.
   - *Communicates with:* Central Agent Orchestrator only.
   - *Not allowed to:* Recommend reducing seats below contractual minimum commitments or call vendor seat APIs directly.
4. **Renewal Intelligence Agent** ([spec](docs/agents/RENEWAL_AGENT.md))
   - *What & Why:* Evaluates upcoming renewals and notice deadlines, combines spend/usage signals into decision briefs, and drafts non-renewal notices.
   - *Inputs / Outputs:* Receives contract dates and spend/usage summaries; outputs risk-scored `RenewalBrief`s and `PROPOSE_NON_RENEWAL_NOTICE` intents.
   - *Communicates with:* Central Agent Orchestrator only.
   - *Not allowed to:* Compute deadlines via LLM (uses deterministic timezone-aware math) or dispatch legal notices directly.
5. **SLA Recovery Agent** ([spec](docs/agents/SLA_AGENT.md))
   - *What & Why:* Evaluates uptime/incident telemetry against contract-specific SLA thresholds, exclusion windows, and credit formulas.
   - *Inputs / Outputs:* Receives SLA events and compiled SLA policy rules; outputs breach findings, eligible credit amounts, and `PROPOSE_SLA_CLAIM` intents.
   - *Communicates with:* Central Agent Orchestrator only.
   - *Not allowed to:* Hardcode universal SLA credit formulas or submit claims externally.
6. **Verification Agent** ([spec](docs/agents/VERIFICATION_AGENT.md))
   - *What & Why:* Independently verifies that external actions executed by the Execution Gateway actually took effect and match the intended payload.
   - *Inputs / Outputs:* Receives `execution_id` and `intended_payload_hash`; performs read-back via gateway read-back interfaces; outputs `PROVEN`, `MISMATCH`, or `FAILED`.
   - *Communicates with:* Central Agent Orchestrator and Execution Gateway read-back interfaces.
   - *Not allowed to:* Trust an HTTP `200 OK` execution response as proof or re-execute failed actions.

#### Layer E — Deterministic Business and Policy Layer
**This layer never uses an LLM for final policy or financial decisions.**
- **Contract-to-Policy Compiler:** Receives extracted obligations, verifies source evidence, requires human validation for critical or uncertain terms, and compiles versioned `Policy` rules (`MINIMUM_SEAT_COMMITMENT`, `RENEWAL_NOTICE_WINDOW`, `PAYMENT_CAP`, `SLA_CREDIT_FORMULA`).
- **Reconciliation and Rules Engine:** Deterministically compares contract commitments with usage, reconciles invoices with spending, calculates timezone-aware renewal deadlines, and evaluates SLA credit formulas.
- **Policy Decision Engine:** Evaluates every `ProposedAction` in strict precedence order and returns exactly one outcome:
  - `ALLOW`: The action satisfies all mandatory policies and requires no human step-up.
  - `STEP_UP`: Additional human authorization is required before execution.
  - `RETRIEVE_MORE`: Required information or evidence is missing.
  - `BLOCK`: A hard policy, contractual, or security restriction is violated *(non-overridable by approval)*.

#### Layer F — Authorization and Security Layer
- **What it is:** Enforces agent identity/permissions, risk-based authorization, human approval workflows, `SHA-256` canonical payload hashing, `Ed25519` cryptographic signatures, short-lived scoped tokens, single-use token redemption, replay protection, and idempotency checks.
- **Why it exists:** Ensures human approval is cryptographically bound to the **exact** action payload. **If the approved amount, vendor, invoice, or action changes after approval, the `SHA-256` payload hash changes and authorization fails.**
- **Inputs & Outputs:** Receives `ALLOW` or `STEP_UP` decisions; outputs pending `Approval` records and signed, single-use `Ed25519` tokens.
- **Communicates with:** Layer C, Layer E, Layer G, and Layer I.
- **Not allowed to:** Override a `BLOCK` policy decision or execute external adapters directly.

#### Layer G — Controlled Execution Gateway
- **What it is:** The **only** backend component permitted to perform external actions, housing isolated adapters: Mock Payment Adapter, SaaS License Management Adapter, Email & Renewal Notice Adapter, SLA Claim Submission Adapter, and Vendor Administration Adapter *(all simulated/mocked for the MVP)*.
- **Why it exists:** Separates credentialed execution from AI reasoning and authorization.
- **Inputs & Outputs:** Receives `Idempotency-Key`, signed `Ed25519` token, and action payload; verifies token signature, expiry, single-use redemption, and `SHA-256` payload hash before invoking the adapter; returns `ExecutionRecord`.
- **Communicates with:** Layer F (token redemption), external/mock adapters, Layer H (Verification & Audit), and Layer I.
- **Not allowed to:** Execute any request without a freshly redeemed, payload-matching `Ed25519` token or expose adapter credentials to agents.

#### Layer H — Independent Verification and Audit
- **What it is:** Post-execution verification (`VerificationService` + `VerificationAgent`), execution receipts, evidence relationships, and the append-only, `SHA-256` hash-chained `audit_events` ledger.
- **Why it exists:** Execution success is never assumed simply because an adapter returned HTTP `200`. Verification reads back target state independently, and the audit ledger links every decision back to its originating contract clause.
- **Inputs & Outputs:** Reads back adapter state; writes `VerificationRecord`s and immutable hash-chained `AuditEvent`s.
- **Not allowed to:** Modify or delete historical `audit_events` rows.

#### Layer I — PostgreSQL Persistence
- **What it is:** The shared relational source of truth accessed strictly through module-specific SQLAlchemy repositories and versioned via Alembic.
- **Logical Data Groups:**
  1. Identity and tenants (`tenants`, `users`, `agents`)
  2. Vendors and contracts (`vendors`, `contracts`, `contract_documents`)
  3. Contract clauses and obligations (`contract_clauses`, `obligations`)
  4. Policies and policy versions (`policies`, `policy_versions`)
  5. Invoices and spending (`invoices`, `payments`)
  6. Licenses and usage events (`subscriptions`, `licenses`, `usage_events`)
  7. SLA events and claims (`sla_events`, `sla_claims`)
  8. Agent workflows and tasks (`workflows`, `agent_tasks`, `outbox_events`)
  9. Approvals and authorization tokens (`approvals`, `authorization_tokens`)
  10. Execution and verification records (`execution_records`, `verification_records`, `idempotency_records`)
  11. Audit events (`audit_events`)
- **Not allowed to:** Act as an agent or orchestrator; agents never receive unrestricted database credentials.

For deeper module specs, see [ARCHITECTURE.md](ARCHITECTURE.md), [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md), and [docs/DATABASE_DESIGN.md](docs/DATABASE_DESIGN.md).

---

## How S5 Works — From Contract Upload to Verified Execution

> [!NOTE]
> The values below (**₹24,00,000**, **25 seats**, **20 minimum committed seats**, **90-day notice**, **16 active / 9 dormant users**) are **illustrative demo data**, not actual customer records.

Suppose an organization uploads a SaaS vendor agreement stating:
- **Annual contract value:** ₹24,00,000
- **Purchased seats:** 25
- **Minimum committed seats:** 20
- **Renewal notice period:** 90 days

Meanwhile, the organization's SSO telemetry shows:
- **16 active users**
- **9 dormant users**

Here is the exact sequence of how S5 processes this scenario:

1. **STEP 1 — Contract ingestion:** React uploads the contract PDF to FastAPI (`POST /api/v1/documents`). FastAPI validates the file size/MIME type, computes its `SHA-256` hash, stores the document, and runs the **Hybrid PDF Pipeline**: **PyMuPDF** extracts page-level text, **Text Quality Assessment** checks density/garbled characters, and **Conditional OCR** *(RapidOCR)* runs only on scanned/unusable pages while preserving `page_number` and `extraction_method` (`DIRECT_TEXT` or `OCR`). See [docs/CONTRACT_INGESTION_AND_OCR.md](docs/CONTRACT_INGESTION_AND_OCR.md).
2. **STEP 2 — Contract intelligence:** The Workflow Orchestrator dispatches the **Contract Intelligence Agent**, which extracts the renewal term, 90-day notice period, ₹24,00,000 value, and 20-seat minimum commitment with page-level `EvidenceRef`s.
3. **STEP 3 — Policy compilation:** The **Contract-to-Policy Compiler** converts the minimum seat commitment (`20`) and renewal notice (`90 days`) into versioned policy rules. Critical rules enter human validation before becoming `ACTIVE`.
4. **STEP 4 — Usage reconciliation:** The Orchestrator dispatches the **Usage Intelligence Agent** to analyze SSO telemetry. The deterministic **Reconciliation and Rules Engine** identifies 9 dormant users, but enforces the active `MINIMUM_SEAT_COMMITMENT = 20` rule: only **5 seats** (`25 - max(16, 20) = 5`) can be safely removed. S5 never recommends reducing the commitment below 20.
5. **STEP 5 — Action proposal:** The Usage Intelligence Agent returns a structured `AgentResult` proposing `SEAT_DOWNGRADE` from **25 to 20 seats**. It does not execute the change.
6. **STEP 6 — Policy evaluation:** The **Policy Decision Engine** checks the active minimum-seat policy, agent permissions, and proposed target (`20 >= 20`) and returns `STEP_UP` (human approval required for vendor seat modification).
7. **STEP 7 — Authorization:** The workflow pauses in `WAITING_APPROVAL`. A human reviewer inspects the evidence in the React Approval Center and approves the exact `SHA-256` payload hash (`target_seats: 20`).
8. **STEP 8 — Execution:** The **Authorization Service** issues a short-lived, single-use `Ed25519` token bound to that payload hash. The **Execution Gateway** verifies the token, redeems it atomically in PostgreSQL, checks the `Idempotency-Key`, and invokes the **Mock SaaS License Management Adapter**.
9. **STEP 9 — Verification:** The **Verification Agent** independently reads back the vendor-side seat count from the adapter to confirm the allocation actually changed to **20** (`PROVEN`), rather than trusting the execution response.
10. **STEP 10 — Audit:** S5 appends hash-chained `AuditEvent`s linking the original contract clause, compiled policy, SSO evidence, policy decision, human approval, token ID, execution record, and verification result—traceable end-to-end from the React Audit & Evidence History view.

---

## Multi-Agent Orchestration

S5 strictly prohibits uncontrolled agent-to-agent loops. All agents communicate **only** through the centralized **Workflow Orchestrator**, which persists workflow state and task results in PostgreSQL.

```mermaid
sequenceDiagram
    autonumber
    title S5 Multi-Agent Orchestration (LangGraph + PostgreSQL Checkpoints)

    actor U as User
    participant R as React UI
    participant F as FastAPI
    participant O as LangGraph Orchestrator
    participant CA as Contract Agent
    participant UA as Usage Agent
    participant PC as Policy Compiler
    participant PE as Policy Engine
    participant AP as Approval Service
    participant AZ as Authorization Service
    participant GW as Execution Gateway
    participant VA as Verification Agent
    participant DB as PostgreSQL

    U->>R: Upload contract & trigger seat check
    R->>F: POST /contracts/upload & /workflows
    F->>DB: Store document & create Workflow (RUNNING)
    F->>O: Start workflow execution

    par Independent Analysis (Controlled by Orchestrator)
        O->>CA: Dispatch Contract Extraction Task
        CA-->>O: AgentResult (min_seats=20, notice=90d + EvidenceRefs)
    and
        O->>UA: Dispatch Usage Reconciliation Task
        UA-->>O: AgentResult (active=16, dormant=9, safe_remove=5)
    end

    O->>DB: Persist validated AgentResults
    O->>PC: Compile validated obligations to PolicyVersion
    PC->>DB: Store PolicyVersion (ACTIVE)

    O->>PE: Evaluate ProposedAction (SEAT_DOWNGRADE 25 -> 20)
    PE->>DB: Read active PolicyVersion
    PE-->>O: PolicyDecision = STEP_UP

    O->>AP: Create payload-bound Approval (SHA-256)
    AP->>DB: Persist Approval (PENDING) & pause Workflow (WAITING_APPROVAL)
    U->>R: Review evidence & approve exact payload
    R->>F: POST /approvals/{id}/approve
    F->>AP: Verify payload_hash & mark APPROVED
    AP->>DB: Update Approval (APPROVED)

    O->>AZ: Request scoped token for approved payload
    AZ->>DB: Persist authorization_tokens (ISSUED, key_id)
    AZ-->>O: Signed Ed25519 Authorization Envelope

    O->>GW: Execute with token + Idempotency-Key
    GW->>DB: Atomic redeem token & check idempotency
    GW-->>O: ExecutionRecord (EXECUTED)

    O->>VA: Dispatch independent verification
    VA->>GW: Read-back seat count from Mock SaaS Adapter
    GW-->>VA: Current seats = 20
    VA-->>O: VerificationResult (PROVEN)

    O->>DB: Persist VerificationRecord & hash-chained AuditEvents
    O-->>F: Workflow COMPLETED
    F-->>R: Display verified result & evidence chain
```

---

## Secure Action Execution

The sequence below illustrates a **₹5,00,000** vendor payment *(illustrative demo amount)*, demonstrating how payload-bound `SHA-256` hashing, single-use `Ed25519` tokens, idempotency, independent verification, and tamper rejection work together.

```mermaid
sequenceDiagram
    autonumber
    title S5 Secure Action Execution (Vendor Payment ₹5,00,000)

    participant SA as Spend Agent
    participant O as Workflow Orchestrator
    participant PE as Policy Engine
    participant H as Human Reviewer
    participant AP as Approval Service
    participant AZ as Authorization Service
    participant GW as Execution Gateway
    participant MP as Mock Payment Adapter
    participant VA as Verification Agent
    participant AL as Audit Ledger (PostgreSQL)

    SA-->>O: Propose EXECUTE_PAYMENT (₹5,00,000, vendor_001, inv_104)
    O->>PE: Validate vendor, invoice, contract cap, budget & permissions
    PE-->>O: Outcome = STEP_UP (High-value payment requires approval)

    O->>AP: Compute phash = SHA-256(canonical_json(payload))
    AP-->>H: Present exact amount, vendor, invoice & phash
    H->>AP: Approve exact payload (phash)
    AP->>AZ: Trigger scoped token issuance for phash
    AZ-->>O: Short-lived, single-use Ed25519 token (bound to phash)

    O->>GW: Execute payment (token + Idempotency-Key + payload)
    GW->>GW: Verify Ed25519 signature, agent identity, scope & expiry
    GW->>GW: Recompute SHA-256(payload) == token.phash

    alt Payload modified post-approval (e.g. ₹5,00,000 -> ₹5,50,000)
        GW-->>O: 403 Forbidden (Payload hash mismatch — execution rejected)
        GW->>AL: Log security tamper alert
    else Payload matches & token is ISSUED
        GW->>AL: Atomic redemption (ISSUED -> REDEEMED) & idempotency check
        GW->>MP: Execute simulated ₹5,00,000 transfer
        MP-->>GW: Simulated external_tx_id
        GW-->>O: ExecutionRecord (EXECUTED)
        O->>VA: Independently verify transaction
        VA->>MP: Read-back transaction status & amount
        MP-->>VA: Confirmed ₹5,00,000 settled
        VA-->>O: VerificationResult (PROVEN)
        O->>AL: Append hash-chained AuditEvent chain
    end
```

---

## Why This Architecture?

| Design Decision | Rationale |
| :--- | :--- |
| **Modular monolith initially** | Keeps ACID transactions across policy evaluation, token redemption, and audit logging simple, while avoiding premature distributed-systems overhead. |
| **Agents as logical modules, not microservices** | Eliminates network hops, serialization drift, and operational complexity while preserving strict module interfaces and ownership boundaries. |
| **Centralized orchestration** | Prevents runaway agent-to-agent loops, enforces timeouts and retries, and provides deterministic pause/resume for human approvals. |
| **Deterministic financial calculations** | LLMs are probabilistic and unsuitable for currency arithmetic, invoice fingerprinting, minimum-seat floors, or timezone-aware deadlines. |
| **No LLM final authorization decisions** | Untrusted contract text could contain prompt injections; deterministic Policy Engine rules (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`) guarantee predictable enforcement. |
| **Approval bound to exact payload (`SHA-256`)** | Prevents an approved ₹5,00,000 payment from being altered to a different amount, vendor, or invoice before execution. |
| **Execution isolated behind a gateway** | Ensures no AI agent ever holds payment or vendor admin credentials, and enforces single-use `Ed25519` tokens and idempotency in one auditable choke point. |
| **Independent verification** | An HTTP `200` from an external API does not prove business state changed; read-back verification detects partial failures, silent drops, or mismatches. |
| **PostgreSQL as initial source of truth** | Provides ACID guarantees, row-level locking for linear audit hash chains, `SKIP LOCKED` task queues, and strict `tenant_id` isolation without Kafka or Redis. |
| **Mock adapters before real integrations** | Allows full end-to-end testing of policy, approval, cryptographic token, and verification flows with zero financial risk before live credentials are introduced. |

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
