# Contributing to `ingestion`

- **Module Purpose**: Validate, normalize, deduplicate, and store external documents and telemetry.
- **Scope & Ownership**: File validation, SHA-256 content hashing, PyMuPDF text extraction, adapter normalization, provenance metadata.
- **Allowed Changes**: Add new ingestion adapters, MIME/schema validators, deduplication rules.
- **Out of Scope (Forbidden)**: Business policy evaluation, LLM clause interpretation, payment execution, or cross-tenant queries.
- **Input / Output Contracts**: Strict Pydantic schemas; returns normalized domain DTOs with `source_provenance` and `sha256_hash`.
- **Dependencies**: Core DB (via module repository), storage abstraction, PyMuPDF (`fitz`).
- **Database Ownership**: `contract_documents`, `usage_events`, `sla_events`.
- **Security Requirements**: Enforce max upload size, magic-byte MIME check, UUID storage paths (no path traversal), `tenant_id` scoping.
- **Error Handling & Logging**: Reject malformed payloads with `422`; log `tenant_id`, `sha256_hash`, `adapter_name` (never raw file contents).
- **Testing & Acceptance Criteria**: Unit tests for duplicate detection, oversized/corrupt PDF rejection, and tenant isolation.
- **PR Checklist**: Schema validated, no direct agent/policy calls, tests pass.
- **Example Task**: `P2-001` — Implement PDF upload endpoint with SHA-256 deduplication and PyMuPDF page text extraction.
