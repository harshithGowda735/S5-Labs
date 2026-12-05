# S5 Architecture & Workflow Diagrams

All 10 core S5 diagrams in Mermaid, aligned with [ARCHITECTURE.md](../../ARCHITECTURE.md), [SYSTEM_DESIGN.md](../SYSTEM_DESIGN.md), [DATABASE_DESIGN.md](../DATABASE_DESIGN.md), and [AGENT_ORCHESTRATION.md](../AGENT_ORCHESTRATION.md).

---

## 1. Overall System Architecture

```mermaid
flowchart TB
    UI["React + TS Console (Phase 9)"] --> API["FastAPI Modular Monolith (/api/v1)"]
    API --> ING["Ingestion Layer (PyMuPDF + Conditional OCR)"]
    API --> ORCH["LangGraph Workflow Orchestrator<br/>(Typed State + PostgreSQL Checkpoints)"]
    ORCH <--> AG["Bounded AI Agents (6)"]
    ORCH --> COMP["Contract-to-Policy Compiler"]
    ORCH --> POL["Deterministic Policy Engine"]
    COMP --> POL
    POL --> AUTH["Authorization Service (Approvals + Ed25519)"]
    AUTH --> GW["Execution Gateway (Mock Adapters)"]
    GW --> VER["Independent Verification Service"]
    ORCH --> AUD["Hash-Chained Audit Ledger & Evidence Graph"]
    POL --> AUD
    AUTH --> AUD
    GW --> AUD
    VER --> AUD
    API <--> DB[("PostgreSQL 16+")]
```

---

## 2. Multi-Agent Orchestration (LangGraph)

```mermaid
flowchart LR
    REQ["Request / Schedule"] --> ORCH["LangGraph Orchestrator<br/>(WorkflowState + PostgreSQL Checkpointer)"]
    ORCH -->|"Node 1"| CA["Contract Agent"]
    ORCH -->|"Node 2 (Parallel)"| SA["Spend Agent"]
    ORCH -->|"Node 3 (Parallel)"| UA["Usage Agent"]
    ORCH -->|"Node 4"| RA["Renewal Agent"]
    ORCH -->|"Node 5"| SLA["SLA Agent"]
    CA -->|"AgentResult"| VAL["Pydantic Schema Validator"]
    SA -->|"AgentResult"| VAL
    UA -->|"AgentResult"| VAL
    RA -->|"AgentResult"| VAL
    SLA -->|"AgentResult"| VAL
    VAL --> DET["Deterministic Python Services & Policy Engine"]
    DET -->|"Conditional Edge: STEP_UP"| INT["Human-in-the-Loop Interrupt<br/>(Pause & Resume from Checkpoint)"]
    INT -->|"APPROVED"| AUTH["Authorization & Execution Gateway"]
    DET -->|"Conditional Edge: ALLOW"| AUTH
    AUTH --> VA["Verification Agent (Post-Execution)"]
```

---

## 3. Contract Ingestion & Policy Compilation

```mermaid
flowchart LR
    PDF["Document Upload (PDF)"] --> VAL["File Validation (SHA-256)"]
    VAL --> PYM["PyMuPDF Page Extraction"]
    PYM --> QUAL["Text Quality Assessment"]
    QUAL -->|"Pass"| MAP["Evidence & Page Mapping (DIRECT_TEXT)"]
    QUAL -->|"Fail / Scanned"| OCR["Conditional OCR (RapidOCR)"]
    OCR --> MAP
    MAP --> CA["Contract Intelligence Agent"]
    CA -->|"confidence >= 0.85 & DIRECT_TEXT"| REV_OK["Human Validation Queue"]
    CA -->|"confidence < 0.85 or OCR"| REV["NEEDS_REVIEW Queue"]
    REV --> REV_OK
    REV_OK -->|"APPROVED"| COMP["Contract-to-Policy Compiler"]
    COMP --> PV["PolicyVersion (ACTIVE)"]
    PV --> PE["Deterministic Policy Engine"]
```

---

## 4. Vendor Renewal Workflow

```mermaid
sequenceDiagram
    autonumber
    participant S as Scheduler
    participant O as Orchestrator
    participant R as Renewal Agent
    participant U as Usage & Spend Agents
    participant P as Policy Engine
    participant H as Human Approver
    participant Z as Authorization
    participant G as Execution Gateway
    participant V as Verification Agent
    participant L as Audit Ledger

    S->>O: Renewal Check Trigger
    O->>U: Analyze Seat Usage & Spend (Parallel)
    U-->>O: Structured Summaries
    O->>R: Compute Deadline & Prepare Brief
    R-->>O: RenewalBrief + ProposedAction
    O->>P: Evaluate ProposedAction
    P-->>O: STEP_UP (High Risk)
    O->>H: Request Approval (SHA-256 Payload Hash)
    H-->>Z: Approve Exact Payload
    Z-->>O: Single-Use Ed25519 Token
    O->>G: Execute with Token + Idempotency-Key
    G-->>O: ExecutionRecord
    O->>V: Read-Back Verification
    V-->>O: PROVEN
    O->>L: Append Hash-Chained Audit Events
```

---

## 5. Usage Reconciliation Workflow

```mermaid
flowchart TD
    SSO["SSO Login Telemetry"] --> RECON["Usage Reconciliation"]
    LIC["SaaS License Roster"] --> RECON
    POL["Active Policy: min_seats = 20"] --> RECON
    RECON -->|"purchased=25, active=16, min=20"| CALC["Floor = max(16, 20) = 20<br/>Safely Removable = 5"]
    CALC --> PROP["ProposedAction: SEAT_DOWNGRADE(target=20)"]
    PROP --> PE{"Policy Engine"}
    PE -->|"target < 20"| BLK["BLOCK (Hard Constraint)"]
    PE -->|"target >= 20"| STP["STEP_UP / ALLOW"]
```

---

## 6. Payment Authorization & Execution

```mermaid
sequenceDiagram
    autonumber
    participant O as Orchestrator
    participant P as Policy Engine
    participant Z as Authorization Service
    participant DB as PostgreSQL
    participant G as Execution Gateway
    participant M as Mock Payment Adapter

    O->>P: Evaluate PAYMENT_EXECUTION
    P-->>O: STEP_UP (Approved by Human)
    O->>Z: Canonicalize Payload -> SHA-256 Digest -> Sign Envelope (Ed25519, key_id)
    Z->>DB: Insert authorization_tokens (ISSUED)
    Z-->>O: Signed Ed25519 Authorization Envelope
    O->>G: POST /executions (envelope + signature + idempotency_key + payload)
    G->>G: Verify Ed25519 Signature (signing_keys) & Recompute SHA-256(payload)
    G->>DB: Atomic UPDATE status='REDEEMED' WHERE ISSUED & unexpired
    G->>DB: Check idempotency_records
    G->>M: Execute Mock Payment Adapter
    M-->>G: external_tx_id
```

---

## 7. Human Approval Workflow

```mermaid
stateDiagram-v2
    [*] --> PENDING: Policy Engine returns STEP_UP
    PENDING --> APPROVED: Approver confirms exact payload_hash
    PENDING --> REJECTED: Approver rejects
    PENDING --> EXPIRED: Approval TTL elapsed
    APPROVED --> TOKEN_ISSUED: Ed25519 token minted
    REJECTED --> [*]
    EXPIRED --> [*]
    TOKEN_ISSUED --> [*]
```

---

## 8. SLA Credit Recovery

```mermaid
flowchart LR
    EVT["SLA Uptime & Incident Events"] --> EXC["Filter Excluded Windows"]
    EXC --> UPT["Compute Uptime % (Decimal)"]
    FORM["Compiled Contract SLA Formula"] --> EVAL["Evaluate Breach & Tiered Credit"]
    UPT --> EVAL
    EVAL -->|"Breach Detected"| CLM["Draft SLA Claim (minor units)"]
    CLM --> PE["Policy Engine -> Approval -> Execution Gateway -> Verification"]
```

---

## 9. Evidence Graph

```mermaid
flowchart LR
    C["ContractClause (Page 12)"] --> OB["Obligation (min_seats=20)"]
    OB --> POL["PolicyVersion v1"]
    TEL["SSO/Invoice Telemetry"] --> ACT["ProposedAction"]
    POL --> DEC["PolicyDecision"]
    ACT --> DEC
    DEC --> APP["Approval (payload_hash)"]
    APP --> TOK["Ed25519 Token (jti)"]
    TOK --> EXE["ExecutionRecord"]
    EXE --> VER["VerificationRecord (PROVEN)"]
    VER --> AUD["AuditEvent (seq_num, prev_hash, event_hash)"]
```

---

## 10. Database Entity Relationships

```mermaid
erDiagram
    TENANTS ||--o{ VENDORS : owns
    TENANTS ||--o{ USERS : has
    VENDORS ||--o{ CONTRACTS : has
    CONTRACTS ||--o{ CONTRACT_DOCUMENTS : contains
    CONTRACT_DOCUMENTS ||--o{ CONTRACT_CLAUSES : yields
    CONTRACT_CLAUSES ||--o{ OBLIGATIONS : extracts
    OBLIGATIONS ||--o{ POLICY_VERSIONS : compiles_to
    POLICIES ||--o{ POLICY_VERSIONS : versions
    TENANTS ||--o{ WORKFLOWS : runs
    WORKFLOWS ||--o{ AGENT_TASKS : dispatches
    WORKFLOWS ||--o{ APPROVALS : requests
    APPROVALS ||--o{ AUTHORIZATION_TOKENS : authorizes
    AUTHORIZATION_TOKENS ||--o{ EXECUTION_RECORDS : permits
    EXECUTION_RECORDS ||--o{ VERIFICATION_RECORDS : verified_by
    TENANTS ||--o{ AUDIT_EVENTS : logs
```
