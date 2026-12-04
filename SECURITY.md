# Security Policy

## 1. Security Posture

S5 governs financial controls, vendor contracts, and autonomous AI agent actions. Security is a primary architectural invariant, not an afterthought.

Key invariants:
- **AI agents never hold payment or external vendor credentials.**
- **AI outputs are untrusted** until validated by deterministic schemas, human review (where required), and the Deterministic Policy Engine.
- **All external actions** require a valid, single-use, payload-bound `Ed25519` authorization token and an idempotency key at the Execution Gateway.
- **Strict multi-tenant isolation** via `tenant_id` across all database tables, APIs, workflows, and audit logs.

For full threat modeling and cryptographic design, see [docs/SECURITY_ARCHITECTURE.md](docs/SECURITY_ARCHITECTURE.md).

---

## 2. Supported Versions

S5 is currently in **Phase 0 (Architecture & Foundation)**. No production releases have been published yet.

| Version | Status | Security Updates |
| :--- | :--- | :--- |
| `main` (Phase 0) | Pre-implementation | Active design & review |

---

## 3. Reporting a Vulnerability

**Do NOT open a public GitHub issue for security vulnerabilities.**

If you discover a security vulnerability, prompt-injection bypass, authorization flaw, or tenant-isolation issue:

1. Use GitHub's **Private Vulnerability Reporting** ("Security" tab -> "Report a vulnerability") on `harshithGowda735/S5-Labs`, or contact the repository maintainers directly.
2. Include:
   - Description of the vulnerability and affected module(s).
   - Steps to reproduce or proof-of-concept.
   - Potential impact (e.g., policy bypass, token replay, cross-tenant data leak).
3. We will acknowledge receipt within **48 hours** and provide an initial assessment within **5 business days**.

---

## 4. Security Checklist for Contributors

Every Pull Request affecting financial, contractual, authorization, or agent execution paths must satisfy the security checklist in [CONTRIBUTING.md](CONTRIBUTING.md#5-security-checklist-for-sensitive-prs) and [docs/SECURITY_ARCHITECTURE.md](docs/SECURITY_ARCHITECTURE.md).
