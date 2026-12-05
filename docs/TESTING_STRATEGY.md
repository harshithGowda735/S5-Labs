# S5 Testing Strategy

## 1. Testing Pyramid & Tooling

| Layer | Tools | Scope & Goal |
| :--- | :--- | :--- |
| **Static Analysis** | `ruff`, `mypy` (strict), `tsc --noEmit` | Catch type errors, lint issues, and unused code before runtime. |
| **Unit Tests** | `pytest` | Pure deterministic logic: policy engine, seat floor math, SLA credits, payload hashing, deadline arithmetic. |
| **Integration Tests** | `pytest`, `httpx`, PostgreSQL | API routes, Alembic migrations, atomic token redemption, idempotency, hash-chain appends, mocked LLM flows. |
| **Security & Tamper Tests** | `pytest` | Payload tampering post-approval, token replay races, cross-tenant isolation, prompt-injection fixtures. |
| **Frontend Tests** | `vitest`, Testing Library | Component rendering, Approval Center payload display, form validation. |
| **End-to-End Tests** | `playwright` | Full renewal/payment/approval/evidence workflows against running backend + frontend (Phase 10). |

---

## 2. Mandatory Test Cases for Critical Modules

- **Policy Engine**: Must test `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, `BLOCK`, and verify hard blocks cannot be overridden by approval.
- **Usage Reconciliation**: Must test `purchased=25, active=16, committed_min=20 -> safely_removable=5` (never `< 20`).
- **Authorization**: Must test `403` on modified payload hash, expired token, and concurrent replay of a single-use token.
- **Audit Ledger**: Must test chain verification fails when any historical row is mutated.
- **Agents**: Must use deterministic `MockLLMProvider` fixtures in CI (no live LLM API calls required in unit/integration tests).

### 2.1 Hybrid PDF Extraction & OCR Tests *(Planned — Phase 2)*
- Text-based PDF extracts via PyMuPDF without invoking OCR.
- Scanned PDF triggers conditional OCR fallback.
- Mixed PDF invokes OCR **only** for pages that fail quality assessment.
- Poor text quality (empty, whitespace, garbled `\ufffd`, image-dominant) triggers OCR fallback.
- Original `page_number` and `extraction_method` (`DIRECT_TEXT` vs `OCR`) are preserved.
- OCR confidence scores and low-confidence warnings are handled and routed to review.
- Corrupted PDFs fail safely with `CORRUPTED_PDF` (no silent empty success).
- Password-protected PDFs are detected and rejected cleanly (`PASSWORD_PROTECTED`).
- OCR failures/timeouts are visible and recoverable (`FAILED` / `PARTIAL`).
- Critical clause evidence retains its original `page_number` and `extraction_method`.

### 2.2 Ed25519 Authorization & Replay Tests *(Planned — Phase 6; Test Keys Only)*
- Valid Ed25519 signature verifies against trusted public key.
- Invalid signature fails verification (`403`).
- Modified payload fails verification (`payload_hash` mismatch).
- Wrong public key fails verification.
- Unknown or revoked `key_id` is rejected.
- Expired authorization envelope is rejected.
- Replayed authorization (`status != 'ISSUED'`) is rejected.
- Wrong `tenant_id` is rejected.
- Wrong `agent_id` or `action` is rejected.
- Concurrent redemption attempts result in **exactly one** successful redemption.
- Idempotent execution (`Idempotency-Key`) prevents duplicate external actions.
- Private signing keys are never exposed in API responses, logs, or test outputs.

---

## 3. Running Tests

### PostgreSQL Integration Test Safety Guard
Integration tests in `backend/tests/test_database.py` and `backend/tests/test_auth_and_isolation.py` require an **explicit** `TEST_DATABASE_URL` environment variable pointing to a dedicated PostgreSQL database whose name ends with `_test` (e.g., `s5_test`). They **never** fall back to `DATABASE_URL` and will abort immediately if `TEST_DATABASE_URL` is unset, matches `DATABASE_URL`, or targets a non-`_test` database.

```powershell
# 1. Start PostgreSQL container and create the dedicated s5_test database (one-time)
docker compose up -d postgres
docker exec s5-postgres psql -U s5_user -d s5_dev -c "CREATE DATABASE s5_test;"

# 2. Run pytest, ruff, and mypy against the dedicated test database
cd backend
$env:TEST_DATABASE_URL = "postgresql+psycopg://s5_user:s5_dev_password@localhost:5432/s5_test"
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\ruff.exe check app tests
.\.venv\Scripts\mypy.exe app tests
```
