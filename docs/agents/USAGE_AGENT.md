# Usage Intelligence Agent (`usage_agent`)

## 1. Responsibility
Reconciles SSO login/activity telemetry with SaaS license allocations to classify purchased, assigned, active, dormant, committed, and safely removable seats.

## 2. Input & Output Schemas
- **Input**: `UsageAnalysisInput(tenant_id, vendor_id, subscription_id, dormancy_window_days)`
- **Output (`AgentResult.structured_result`)**: `UsageAnalysisOutput(purchased_seats, assigned_seats, active_seats, dormant_seats, committed_min_seats, safely_removable_seats, dormant_users)`
- **Proposed Actions**: May emit `PROPOSE_SEAT_DOWNGRADE(target_seats)` only when `safely_removable_seats > 0`.

## 3. Allowed Tools
- `fetch_subscription_state(subscription_id)` (read-only)
- `fetch_sso_activity(vendor_id, window_days)` (read-only)
- `fetch_min_seat_policy(vendor_id)` (read-only)

## 4. Mandatory Restrictions
- **Critical Rule**: Must never recommend reducing seats below `committed_min_seats` (e.g., if `purchased=25, active=16, committed_min=20`, `target_seats >= 20`, `safely_removable <= 5`).
- **Never** directly calls vendor seat-management APIs.
