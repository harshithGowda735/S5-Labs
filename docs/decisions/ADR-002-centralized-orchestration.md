# ADR-002: Centralized Orchestration Over Agent Swarm

- **Status**: `ACCEPTED`
- **Date**: 2026-12-04

## Context
Uncontrolled agent-to-agent swarms introduce non-deterministic loops, runaway token costs, and blurred security boundaries.

## Decision
All S5 agents are coordinated by a **centralized deterministic Workflow Orchestrator** using PostgreSQL-persisted DAGs and typed `AgentResult` schemas. Agents never invoke each other directly.

## Consequences
- Predictable state transitions, timeouts, retries, and human-approval pauses.
- Clear auditability of every agent invocation.
