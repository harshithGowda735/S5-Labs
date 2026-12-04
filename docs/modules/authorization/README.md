# Authorization Module (`authorization`)

## Purpose
Implements risk-adaptive authorization, payload-bound human approvals (`SHA-256`), and short-lived, single-use `Ed25519` authorization tokens with atomic replay protection.

## Public Interfaces (Planned)
- `request_approval(tenant_id, workflow_id, action_type, payload) -> Approval`
- `record_approval_decision(tenant_id, approval_id, approver_id, payload_hash, decision) -> Approval`
- `issue_scoped_token(tenant_id, agent_id, action_type, vendor_id, payload, approval_id?) -> SignedToken`
- `redeem_token(tenant_id, signed_token, payload) -> TokenRedemptionResult`

## Database Ownership
`approvals`, `authorization_tokens`, `signing_keys` (public-key metadata only—private signing keys are never stored in ordinary application tables).
