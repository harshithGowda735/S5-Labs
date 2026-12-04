# ADR-004: Deterministic Policy Engine + 4 Outcomes

- **Status**: `ACCEPTED`
- **Date**: 2026-12-04

## Context
LLMs are probabilistic and vulnerable to prompt injection; they cannot be trusted as final financial gatekeepers.

## Decision
All `ProposedAction`s must be evaluated by a 100% deterministic Policy Engine returning `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, or `BLOCK`. Hard `BLOCK` outcomes cannot be overridden by human approval.

## Consequences
- Zero LLM dependency in authorization paths; deterministic unit testability.
