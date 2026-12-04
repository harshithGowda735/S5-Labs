# S5 Multi-Agent Orchestration Specification

## 1. Orchestration Model

S5 uses a **centralized, deterministic Workflow Orchestrator** backed by PostgreSQL (`workflows`, `agent_tasks`, `outbox_events`).

- Agents **do not** discover or invoke each other directly.
- All inter-agent data passing happens through the Orchestrator using validated Pydantic `AgentResult` schemas.
- Independent analysis tasks (e.g., `SpendAgent` + `UsageAgent` during a renewal check) may run in parallel; dependent tasks wait for upstream validation.

---

## 2. Standard `AgentResult` Contract

Every agent returns a Pydantic v2 `AgentResult`:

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
    structured_result: dict[str, Any]  # Typed per agent
    evidence_references: list[EvidenceRef]
    confidence: float  # 0.0 to 1.0
    warnings: list[str]
    proposed_actions: list[ProposedAction]
    created_at: datetime
```

---

## 3. Workflow & Task State Machines

### 3.1 Workflow States
`PENDING` -> `RUNNING` -> (`WAITING_APPROVAL` | `WAITING_EVIDENCE`) -> `EXECUTING` -> `VERIFYING` -> `COMPLETED` | `FAILED` | `CANCELLED` | `BLOCKED`

### 3.2 Agent Task States
`QUEUED` -> `RUNNING` -> `SUCCEEDED` | `NEEDS_REVIEW` | `INSUFFICIENT_EVIDENCE` | `FAILED` | `TIMED_OUT` | `CANCELLED`

---

## 4. Orchestrator Execution Lifecycle

1. Receive user request or scheduled trigger (`idempotency_key` checked).
2. Validate `tenant_id` and caller permissions.
3. Create `Workflow` record (`PENDING` -> `RUNNING`) and correlation ID.
4. Enqueue `AgentTask`s according to workflow DAG.
5. Dispatch independent tasks concurrently; enforce per-task timeout (default 30s) and bounded retries (max 2 with exponential backoff).
6. Validate every `AgentResult` against its agent-specific Pydantic schema.
7. Run deterministic business services (e.g., seat floor check, deadline calculation).
8. Submit `ProposedAction`s to `PolicyEngine`.
   - `BLOCK` -> transition workflow to `BLOCKED`, log audit event, stop.
   - `RETRIEVE_MORE` -> transition to `WAITING_EVIDENCE`, notify caller.
   - `STEP_UP` -> create payload-bound `Approval`, pause workflow in `WAITING_APPROVAL`.
   - `ALLOW` -> proceed directly to `AuthorizationService`.
9. Upon approval (or `ALLOW`), request scoped `Ed25519` token from `AuthorizationService`.
10. Submit token + `idempotency_key` + payload to `ExecutionGateway`.
11. Dispatch `VerificationAgent` to independently read back execution state.
12. Append all events to `AuditLedger` and transition workflow to `COMPLETED` (or `FAILED` if verification fails).

---

## 5. Failure Recovery, Idempotency & Cancellation

- **Idempotency**: Workflow creation accepts `Idempotency-Key` to prevent duplicate workflow runs.
- **Human Approval Pauses**: Workflows in `WAITING_APPROVAL` persist state in PostgreSQL and resume only when an authorized user approves or rejects the exact `payload_hash`.
- **Cancellation**: In-flight workflows can be cancelled before `EXECUTING`; once an external action is redeemed at the `ExecutionGateway`, cancellation is blocked and verification completes.
