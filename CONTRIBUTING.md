# Contributing to S5

Thank you for your interest in contributing to **S5**! Because S5 governs financial controls, contracts, and autonomous agent authorization, we maintain strict engineering, security, and testing standards.

---

## 1. Before You Start

1. Read [ARCHITECTURE.md](ARCHITECTURE.md) and [AGENTS.md](AGENTS.md).
2. Check [docs/DEVELOPMENT_TRACKER.md](docs/DEVELOPMENT_TRACKER.md) and [ROADMAP.md](ROADMAP.md) to find an unassigned task or open issue.
3. Read the **module-specific** `README.md` and `CONTRIBUTING.md` under `docs/modules/<module>/` for the area you plan to touch.
4. Respect module ownership boundaries—never cross-cut into another module's database tables or bypass the Policy Engine / Execution Gateway.

---

## 2. Git Workflow

1. **Never push directly to `main`.**
2. Fork or branch from the latest `main`:
   ```bash
   git checkout main
   git pull origin main
   git checkout -b <type>/<scope>/<short-description>
   ```
3. **Branch Naming Conventions:**
   - `feature/<module>/<short-name>` (e.g., `feature/contract/document-ingestion`, `feature/policy/compiler`)
   - `fix/<module>/<short-name>` (e.g., `fix/audit/hash-validation`)
   - `docs/<short-name>` (e.g., `docs/system-architecture`)
   - `security/<short-name>` (e.g., `security/token-redemption-lock`)
4. **Keep changes focused.** One logical task or bug fix per Pull Request.
5. **Rebase against `main`** before opening your PR to keep history clean.

---

## 3. Conventional Commits

Use [Conventional Commits](https://www.conventionalcommits.org/):

- `feat(policy): add minimum seat commitment evaluator`
- `fix(audit): enforce canonical JSON key sorting before SHA-256`
- `docs(sla): document contract-specific credit formula schema`
- `test(auth): add replay attack test for single-use Ed25519 token`
- `chore(ci): configure ruff and mypy checks`

---

## 4. Code & Documentation Standards

- **Python (Backend)**: Python 3.12+, strict type hints (`mypy`), formatted & linted with `ruff`, Pydantic v2 for all external/agent schemas.
- **TypeScript (Frontend)**: Strict TypeScript, no `any` escapes without justification.
- **No Fake Implementations**: Do not stub an endpoint or security check and mark it as complete. Mock external adapters (e.g., Mock Payment Adapter) must be explicitly named and isolated behind adapter interfaces.
- **Database Migrations**: Any schema change must include an Alembic migration and migration notes in the PR description.
- **Tracker Updates**: Update [docs/DEVELOPMENT_TRACKER.md](docs/DEVELOPMENT_TRACKER.md) when completing a tracked task (only after acceptance criteria and tests pass).

---

## 5. Security Checklist for Sensitive PRs

Any PR touching `policy-engine`, `authorization`, `execution-gateway`, `verification`, `audit-ledger`, or `agents` MUST verify:

- [ ] Tenant isolation (`tenant_id` enforced at query and service boundaries).
- [ ] No unrestricted credentials or secrets in code, logs, or prompts.
- [ ] All inputs validated with Pydantic schemas.
- [ ] Deterministic policy evaluation cannot be bypassed by agent outputs or approvals on hard blocks.
- [ ] Action payloads are hashed (`SHA-256`) and verified before execution.
- [ ] Idempotency and replay protection tests pass.
- [ ] Audit events are emitted for state transitions.

---

## 6. Pull Request Process

1. Fill out `.github/PULL_REQUEST_TEMPLATE.md` completely.
2. Ensure all CI checks (`ruff`, `mypy`, `pytest`, frontend checks) pass.
3. Obtain review from the module's `CODEOWNERS` (see `.github/CODEOWNERS`).
4. Squash or rebase-merge once approved.
