# Audit Ledger Module (`audit-ledger`)

## Purpose
Maintains S5's append-only, hash-chained `audit_events` ledger and end-to-end **Evidence Graph** linking contract clauses to obligations, policies, telemetry, approvals, tokens, executions, and verifications.

## Public Interfaces (Planned)
- `append_event(tenant_id, actor_id, event_type, resource_type, resource_id, payload_hash) -> AuditEvent`
- `verify_tenant_chain(tenant_id) -> ChainVerificationResult`
- `get_evidence_graph(tenant_id, resource_id) -> EvidenceGraph`

## Database Ownership
`audit_events`.
