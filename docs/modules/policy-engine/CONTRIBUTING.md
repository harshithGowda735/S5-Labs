# Contributing to `policy-engine`

- **Module Purpose**: Deterministic compilation of validated obligations and deterministic evaluation of proposed actions.
- **Scope & Ownership**: Policy schemas, compiler, versioning, conflict resolution, 4-outcome evaluator (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).
- **Allowed Changes**: New policy types, deterministic evaluators, compiler templates.
- **Out of Scope (Forbidden)**: **Must NOT** call LLMs, depend on LLM-generated decisions, or allow human approvals to override `BLOCK` outcomes.
- **Input / Output Contracts**: Takes `ProposedAction` + `PolicyContext`; returns `PolicyDecision(outcome, matched_policies, reasons, required_evidence)`.
- **Dependencies**: `contract-intelligence` (validated obligations only), `audit-ledger`.
- **Database Ownership**: `policies`, `policy_versions`.
- **Security Requirements**: Hard constraints (`BLOCK`) must be evaluated before `STEP_UP`; unvalidated obligations cannot compile.
- **Error Handling & Logging**: Fail closed (`BLOCK`) on missing/corrupt policy state; log every evaluation decision.
- **Testing & Acceptance Criteria**: 100% branch coverage on policy precedence and hard-block non-override tests.
- **PR Checklist**: Zero LLM imports, deterministic evaluation order preserved, tests pass.
- **Example Task**: `P3-002` — Implement deterministic `PolicyEngine.evaluate()` with precedence rules.
