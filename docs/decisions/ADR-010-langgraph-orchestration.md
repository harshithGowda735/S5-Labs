# ADR-010: Adopt LangGraph as the Only Agent Orchestration Framework

- **Status**: `ACCEPTED`
- **Date**: 2026-12-05

## Context
S5 requires deterministic, stateful multi-agent orchestration with parallel analysis fan-out, conditional routing, durable PostgreSQL checkpointing, and safe pause/resume for human-in-the-loop approvals—without introducing uncontrolled agent swarms or heavy framework bloat.

## Decision
Adopt **LangGraph** as the **only** agent orchestration framework inside the FastAPI modular monolith, backed by PostgreSQL checkpoint persistence where supported and configured. **Do not** introduce LangChain or CrewAI.

## Strict Boundaries
LangGraph coordinates workflow state, nodes, edges, and human interruptions. It must **never** make final financial authorization decisions, sign authorization envelopes, access Ed25519 private keys, bypass the Deterministic Policy Engine, directly execute external actions, or override human approvals.

## Consequences
- Clean separation: **LangGraph orchestrates. Python decides. Authorization controls. Execution Gateway acts. Verification proves.**
- Minimal dependencies (no LangChain/CrewAI chain abstractions).
- Durable workflow pause/resume across restarts via PostgreSQL checkpoints.
