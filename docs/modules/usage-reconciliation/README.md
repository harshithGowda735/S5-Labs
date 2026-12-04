# Usage Reconciliation Module (`usage-reconciliation`)

## Purpose
Reconciles SSO activity and SaaS license allocations against contract minimum-seat commitments to detect dormant seats and compute safely removable seat counts.

## Public Interfaces (Planned)
- `reconcile_subscription_usage(tenant_id, vendor_id, window_days) -> SeatReconciliationSummary`

## Database Ownership
`subscriptions`, `licenses`.
