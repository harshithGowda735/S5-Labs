# Architecture Decisions Index

This document summarizes all Architecture Decision Records (ADRs) for **S5**. Detailed ADR files live in [`docs/decisions/`](decisions/).

| ID | Title | Status | Summary | Link |
| :--- | :--- | :--- | :--- | :--- |
| **ADR-001** | Modular Monolith First | `ACCEPTED` | Start with a single FastAPI modular monolith + PostgreSQL; avoid microservices/Kafka/K8s until justified. | [ADR-001](decisions/ADR-001-modular-monolith.md) |
| **ADR-002** | Centralized Orchestration Over Agent Swarm | `ACCEPTED` | Central workflow orchestrator controls bounded agents; no free-form agent-to-agent loops. | [ADR-002](decisions/ADR-002-centralized-orchestration.md) |
| **ADR-003** | Defer `pgvector` Until Proven Necessary | `PROPOSED` | Use PostgreSQL `tsvector` + page-level chunking first; enable `pgvector` only if semantic recall is insufficient. | [ADR-003](decisions/ADR-003-pgvector-deferral.md) |
| **ADR-004** | Deterministic Policy Engine + 4 Outcomes | `ACCEPTED` | Separate AI proposals from deterministic `ALLOW`/`STEP_UP`/`RETRIEVE_MORE`/`BLOCK` decisions. | [ADR-004](decisions/ADR-004-deterministic-policy-engine.md) |
| **ADR-005** | Model-Agnostic LLM Abstraction | `PROPOSED` | Define an internal `LLMProvider` protocol supporting structured JSON outputs and a deterministic `MockLLMProvider`. | [ADR-005](decisions/ADR-005-llm-abstraction.md) |
| **ADR-006** | Ed25519 Single-Use Payload-Bound Tokens | `ACCEPTED` | Bind approvals and execution tokens to canonical `SHA-256` payload hashes with atomic DB redemption. | [ADR-006](decisions/ADR-006-ed25519-single-use-tokens.md) |
| **ADR-007** | Ed25519 Key Management Strategy | `OPEN` | Dev uses env-injected keys; production KMS/HSM rotation strategy to be finalized before Phase 6 prod release. | — |
| **ADR-008** | Audit Ledger External Anchoring | `OPEN` | Hash-chained PostgreSQL ledger for MVP; periodic external root anchoring (e.g., S3 Object Lock) to be decided in Phase 8. | — |
| **ADR-009** | PostgreSQL `SKIP LOCKED` Background Worker | `PROPOSED` | Use PostgreSQL-backed task queue + transactional outbox instead of Redis/Celery for MVP. | — |
| **ADR-010** | Adopt LangGraph Only for Orchestration | `ACCEPTED` | Use LangGraph as the sole orchestration framework with PostgreSQL checkpoints; no LangChain or CrewAI. | [ADR-010](decisions/ADR-010-langgraph-orchestration.md) |
