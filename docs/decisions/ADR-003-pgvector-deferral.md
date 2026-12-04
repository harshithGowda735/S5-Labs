# ADR-003: Defer `pgvector` Until Proven Necessary

- **Status**: `PROPOSED`
- **Date**: 2026-12-04

## Context
Adding `pgvector` increases infrastructure/extension coupling in Phase 1–2.

## Decision
Start with deterministic PyMuPDF page chunking and PostgreSQL `tsvector` full-text search. Re-evaluate `pgvector` only if multi-document semantic clause retrieval shows measurable recall gaps.

## Consequences
- Simpler PostgreSQL setup in Phase 1–2; clean migration path to add `embedding vector(...)` later.
