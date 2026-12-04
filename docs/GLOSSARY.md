# S5 Glossary

| Term | Definition |
| :--- | :--- |
| **AgentResult** | Standardized Pydantic output envelope returned by every S5 agent (`task_id`, `status`, `structured_result`, `evidence_references`, `confidence`, `proposed_actions`). |
| **Audit Ledger** | Append-only, hash-chained `audit_events` table recording all state transitions and evidence links. |
| **Canonical Payload Hash** | `SHA-256` digest of deterministic, sorted-key JSON representing an action payload. |
| **Contract-to-Policy Compiler** | Deterministic pipeline that converts human-validated `Obligation` records into versioned, executable `Policy` rules. |
| **Deterministic Policy Engine** | Rule evaluator returning `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, or `BLOCK` without LLM involvement. |
| **Evidence Graph** | Traceable lineage linking `ContractClause -> Obligation -> Policy -> Telemetry -> ProposedAction -> PolicyDecision -> Approval -> Token -> Execution -> Verification`. |
| **Execution Gateway** | The sole component permitted to execute external actions via idempotent, token-verifying adapters. |
| **Idempotency Key** | Client- or orchestrator-supplied key ensuring repeated execution requests do not cause duplicate external side effects. |
| **Minimum Seat Commitment** | Contractual floor below which SaaS seat count cannot be reduced. |
| **Obligation** | A structured contractual requirement (e.g., notice period, SLA threshold, seat floor) extracted from a `ContractClause`. |
| **ProposedAction** | A non-executable intent emitted by an agent or service that must pass through the Policy Engine and Authorization Service. |
| **STEP_UP** | Policy Engine outcome requiring payload-bound human approval before authorization. |
| **Verification** | Independent read-back check proving an external action actually occurred and matches the intended payload. |
