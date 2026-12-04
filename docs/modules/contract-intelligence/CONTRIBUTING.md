# Contributing to `contract-intelligence`

- **Module Purpose**: Extract structured clauses and obligations from contracts with verifiable page-level evidence.
- **Scope & Ownership**: Document segmentation, `ContractAgent` orchestration, excerpt verification, confidence scoring, human review routing.
- **Allowed Changes**: Prompt templates (with injection delimiters), Pydantic extraction schemas, cross-field validators.
- **Out of Scope (Forbidden)**: **Must NOT** activate executable policies directly, make payment authorization decisions, or execute vendor actions.
- **Input / Output Contracts**: Takes `ContractDocument`; emits `ContractClause` and `Obligation` (`PENDING_VALIDATION` / `NEEDS_REVIEW`).
- **Dependencies**: `ingestion` (read), `LLMProvider`, `audit-ledger`.
- **Database Ownership**: `contracts`, `contract_clauses`, `obligations`.
- **Security Requirements**: Treat contract text as untrusted data; verify every cited excerpt exists on the cited page; enforce `tenant_id`.
- **Error Handling & Logging**: Flag scanned PDFs as `INSUFFICIENT_EVIDENCE`; log confidence scores and correlation IDs.
- **Testing & Acceptance Criteria**: Fixture-based tests with `MockLLMProvider`, prompt-injection resistance tests, excerpt verification tests.
- **PR Checklist**: Excerpt anchor enforced, no auto-activation of policies, tests pass.
- **Example Task**: `P2-003` — Implement `ContractAgent` clause extractor with page-level excerpt verification.
