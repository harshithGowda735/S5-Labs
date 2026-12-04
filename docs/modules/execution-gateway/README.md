# Execution Gateway Module (`execution-gateway`)

## Purpose
The **only** component in S5 permitted to execute approved external actions. Enforces token verification, idempotency, adapter isolation, and structured execution recording.

## Public Interfaces (Planned)
- `execute_action(tenant_id, idempotency_key, signed_token, action_type, payload) -> ExecutionRecord`
- Adapter interfaces: `PaymentAdapter`, `SeatManagementAdapter`, `NoticeDeliveryAdapter`, `SLAClaimAdapter`, `VendorAdminAdapter` (all mocked for MVP).

## Database Ownership
`execution_records`, `payments`, `idempotency_records`.
