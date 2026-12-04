# Policy Engine Module (`policy-engine`)

## Purpose
Contains the **Contract-to-Policy Compiler** and the **Deterministic Policy Engine**. Converts validated `Obligation`s into versioned `Policy` rules and evaluates `ProposedAction`s into `ALLOW`, `STEP_UP`, `RETRIEVE_MORE`, or `BLOCK`.

## Public Interfaces (Planned)
- `compile_obligation_to_policy(tenant_id, obligation_id, actor_id) -> PolicyVersion`
- `evaluate_action(tenant_id, proposed_action, context) -> PolicyDecision`

## Database Ownership
`policies`, `policy_versions`.
