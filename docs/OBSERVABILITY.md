# S5 Observability Specification

## 1. Structured Logging

All backend services and agents emit structured JSON logs to `stdout` containing:
- `timestamp` (UTC ISO-8601)
- `level` (`INFO`, `WARNING`, `ERROR`)
- `service` / `module`
- `correlation_id` (propagated from HTTP `X-Correlation-ID` or workflow creation)
- `tenant_id`
- `workflow_id`, `task_id`, `agent_id` (when inside a workflow)
- `event` (machine-readable event name)

**Redaction Rule**: Logger middleware MUST redact `Authorization`, `S5_LLM_API_KEY`, `S5_JWT_SECRET`, private keys, and raw token strings.

---

## 2. Health Checks

- `GET /health/live`: Confirms FastAPI process is responsive (`200 OK`).
- `GET /health/ready`: Verifies PostgreSQL connectivity (`SELECT 1`) and critical configuration presence (`200 OK` or `503 Service Unavailable`).

---

## 3. Key Metrics (Planned)

- Workflow throughput and duration by `workflow_type` and `status`.
- Agent task latency, confidence distribution, and `NEEDS_REVIEW` rate.
- Policy Engine decision counts (`ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`).
- Token redemption failures (expired, replay, hash mismatch) — high-priority security alert.
- Verification outcomes (`PROVEN`, `MISMATCH`, `FAILED`).
