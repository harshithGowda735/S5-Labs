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

---

## 3. Running Tests (Planned — Phase 1+)

```bash
# Backend (once backend/ is initialized in Phase 1)
pytest
ruff check backend tests
mypy backend
```
