# Verification Agent (`verification_agent`)

## 1. Responsibility
Independently verifies that an action executed by the Execution Gateway actually took effect in the target system, matches the intended payload, was not duplicated, and is recorded in the Audit Ledger.

## 2. Input & Output Schemas
- **Input**: `VerificationInput(tenant_id, execution_id, adapter_name, intended_payload_hash, external_tx_id)`
- **Output (`AgentResult.structured_result`)**: `VerificationOutput(verification_status: PROVEN | MISMATCH | FAILED, readback_snapshot, discrepancies: list[str])`

## 3. Allowed Tools
- `read_back_external_state(adapter_name, external_tx_id)` (read-only)
- `fetch_execution_record(execution_id)` (read-only)

## 4. Mandatory Restrictions
- **Never** trusts the Execution Gateway's HTTP 200 / success response as proof; must perform independent read-back.
- **Never** mutates external state or re-executes failed actions.
