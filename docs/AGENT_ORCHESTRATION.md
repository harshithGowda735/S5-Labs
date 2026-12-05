# S5 Multi-Agent Orchestration Specification (LangGraph)

> **Architectural Rule:** **LangGraph** is the **only** agent orchestration framework in S5 (see [ADR-010](decisions/ADR-010-langgraph-orchestration.md)). **LangChain** and **CrewAI** are **not** used and must not be introduced.
>
> **Core Principle:** **LangGraph orchestrates. Python decides. Authorization controls. Execution Gateway acts. Verification proves.**

---

## 1. Orchestration Model

S5 uses **LangGraph** inside the FastAPI modular monolith (`backend/app/orchestration/`) to coordinate stateful, deterministic workflow graphs backed by **PostgreSQL** (`workflows`, `agent_tasks`, `outbox_events`, and LangGraph PostgreSQL checkpoint tables).

- **Centralized Graph Control**: Agents **do not** discover, invoke, or loop with one another directly. All transitions are governed by explicit LangGraph nodes and edges.
- **No LangChain / CrewAI**: S5 uses LangGraph's graph/state/checkpoint runtime directly, paired with S5's own model-agnostic `LLMProvider` abstraction and Pydantic v2 schemas.
- **Separation of Concerns**:
  - **LangGraph** manages graph execution, parallel node fan-out, conditional routing, retries/timeouts, checkpointing, and human-in-the-loop interruptions.
  - **Ordinary Python Services** perform all deterministic financial calculations, contract constraints, and Policy Engine decisions (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).
  - **Authorization Service & Execution Gateway** remain completely independent of LangGraph.

---

## 2. Typed Workflow State & Structured Agent Contracts

### 2.1 Shared LangGraph `WorkflowState`
Every LangGraph execution operates over a strictly typed state object:

```python
class WorkflowState(BaseModel):
    workflow_id: UUID
    tenant_id: UUID
    correlation_id: UUID
    workflow_type: WorkflowType
    status: WorkflowStatus
    contract_id: UUID | None = None
    vendor_id: UUID | None = None
    agent_results: dict[str, AgentResult] = Field(default_factory=dict)
    evidence_references: list[EvidenceRef] = Field(default_factory=list)
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    policy_decisions: list[PolicyDecision] = Field(default_factory=list)
    approval_id: UUID | None = None
    approval_status: ApprovalStatus | None = None
    execution_id: UUID | None = None
    verification_status: VerificationStatus | None = None
    errors: list[str] = Field(default_factory=list)
```

### 2.2 Standard `AgentResult` Contract
Every specialized agent (`contract_agent`, `spend_agent`, `usage_agent`, `renewal_agent`, `sla_agent`, `verification_agent`) returns a Pydantic v2 `AgentResult`:

```python
class AgentTaskStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"

class AgentResult(BaseModel):
    task_id: UUID
    tenant_id: UUID
    agent_id: str
    status: AgentTaskStatus
    structured_result: dict[str, Any]  # Validated against agent-specific Pydantic model
    evidence_references: list[EvidenceRef]
    confidence: float  # 0.0 to 1.0
    warnings: list[str]
    proposed_actions: list[ProposedAction]
    created_at: datetime
```

---

## 3. LangGraph Graph Mechanics

### 3.1 Nodes
1. **Validation & Context Node**: Verifies `tenant_id`, `idempotency_key`, and workflow inputs.
2. **Specialized Agent Nodes**: Wrappers around the 6 bounded agents (`ContractAgent`, `SpendAgent`, `UsageAgent`, `RenewalAgent`, `SLAAgent`, `VerificationAgent`). Independent analysis nodes (e.g., `SpendAgent` + `UsageAgent`) fan out in parallel and merge into `WorkflowState`.
3. **Deterministic Business Service Nodes**: Ordinary Python services (seat-floor enforcement, invoice fingerprinting, deadline math, SLA credit formulas).
4. **Policy Evaluation Node**: Calls the **Deterministic Policy Engine** (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).
5. **Human-in-the-Loop Interrupt Node**: Pauses graph execution when `STEP_UP` or `NEEDS_REVIEW` is required.
6. **Execution & Verification Dispatch Nodes**: Submits authorized requests to the independent **Authorization Service** and **Execution Gateway**, then routes to `VerificationAgent`.

### 3.2 Edges & Conditional Routing
- **Static Edges**: Connect mandatory sequential stages (e.g., `execution_dispatch -> verification_node -> audit_finalize`).
- **Conditional Edges (`add_conditional_edges`)**:
  - After **Policy Engine Node**:
    - `BLOCK` -> `audit_and_terminate_blocked`
    - `RETRIEVE_MORE` -> `await_additional_evidence`
    - `STEP_UP` -> `human_approval_interrupt`
    - `ALLOW` -> `authorization_and_execution`
  - After **Human Approval Interrupt**:
    - `APPROVED` (with matching `SHA-256` `payload_hash`) -> `authorization_and_execution`
    - `REJECTED` / `EXPIRED` -> `audit_and_terminate_rejected`

### 3.3 PostgreSQL Checkpointing & Human-in-the-Loop Interruptions
- **Checkpointing**: LangGraph uses PostgreSQL-backed checkpoint persistence (`PostgresSaver` / `AsyncPostgresSaver` where supported and configured) keyed by `thread_id = f"{tenant_id}:{workflow_id}"`.
- **Pause & Resume**: When the graph hits a human-approval `interrupt`, the checkpoint is durably saved in PostgreSQL and the workflow enters `WAITING_APPROVAL`. When an authorized reviewer approves or rejects the exact `SHA-256` `payload_hash` via FastAPI (`POST /api/v1/approvals/{id}/approve`), the orchestrator resumes the graph from the persisted checkpoint with the verified approval decision.

---

## 4. Strict LangGraph Boundaries

LangGraph **coordinates workflows only**. It **MUST NOT**:
- Make final financial authorization decisions.
- Sign authorization envelopes.
- Access `Ed25519` private keys.
- Bypass the Deterministic Policy Engine.
- Directly execute payment or vendor actions.
- Override human approval requirements.

---

## 5. Workflow & Task State Machines

- **Workflow States**: `PENDING` -> `RUNNING` -> (`WAITING_APPROVAL` | `WAITING_EVIDENCE`) -> `EXECUTING` -> `VERIFYING` -> `COMPLETED` | `FAILED` | `CANCELLED` | `BLOCKED`
- **Agent Task States**: `QUEUED` -> `RUNNING` -> `SUCCEEDED` | `NEEDS_REVIEW` | `INSUFFICIENT_EVIDENCE` | `FAILED` | `TIMED_OUT` | `CANCELLED`
- **Idempotency & Cancellation**: Workflow creation enforces `Idempotency-Key`. Cancellation is permitted before `EXECUTING`; once a token is redeemed at the Execution Gateway, cancellation is blocked and verification completes.
