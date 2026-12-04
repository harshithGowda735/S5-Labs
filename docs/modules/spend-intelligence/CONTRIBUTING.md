# Contributing to `spend-intelligence`

- **Module Purpose**: Deterministic invoice matching, duplicate detection, and spend anomaly analysis.
- **Scope & Ownership**: Invoice fingerprinting, contract cap comparison, z-score anomaly detection, `SpendAgent` summary integration.
- **Allowed Changes**: Matching rules, statistical anomaly detectors, currency minor-unit helpers.
- **Out of Scope (Forbidden)**: **Must NOT** use LLMs for financial calculations or execute payments.
- **Input / Output Contracts**: Reads `invoices`, ERP spend, and active `policies`; outputs `InvoiceMatchResult` and `ProposedAction`.
- **Dependencies**: `ingestion`, `policy-engine` (read), `audit-ledger`.
- **Database Ownership**: `invoices`.
- **Security Requirements**: Integer minor-unit currency arithmetic (`amount_minor`), `tenant_id` isolation, unique fingerprint constraint.
- **Error Handling & Logging**: Flag currency mismatches or duplicate fingerprints clearly without silent coercion.
- **Testing & Acceptance Criteria**: Unit tests for duplicate fingerprint detection, minor-unit rounding, and anomaly thresholds.
- **PR Checklist**: Zero float currency math, zero LLM arithmetic, tests pass.
- **Example Task**: `P4-001` — Implement invoice fingerprint deduplication and contract cap matcher.
