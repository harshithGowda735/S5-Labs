# ADR-006: Ed25519 Single-Use Payload-Bound Tokens

- **Status**: `ACCEPTED`
- **Date**: 2026-12-04

## Context
If an approved action payload is modified between approval and execution, or if a token is replayed, unauthorized financial transfers could occur.

## Decision
Bind every human approval and `Ed25519` authorization token to `SHA-256(canonical_json(payload))`, enforce short TTLs, and redeem tokens atomically in PostgreSQL (`ACTIVE -> REDEEMED`).

## Consequences
- Cryptographic and transactional guarantee against payload tampering and replay attacks.
