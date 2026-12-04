# ADR-001: Modular Monolith First

- **Status**: `ACCEPTED`
- **Date**: 2026-12-04

## Context
Early-stage platforms often over-engineer with microservices, Kafka, and Kubernetes before domain boundaries stabilize, slowing iteration and complicating transactional guarantees.

## Decision
S5 will be built as a **single FastAPI modular monolith** backed by **PostgreSQL 16+**, with strict internal module directories and explicit public interfaces.

## Consequences
- ACID transactions across policy evaluation, token redemption, and audit appending are trivial.
- Zero distributed-systems operational overhead for MVP.
- Modules remain extractable later because database ownership and interfaces are strictly separated.
