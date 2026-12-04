# Contract Intelligence Module (`contract-intelligence`)

## Purpose
Segments contract documents, runs `ContractAgent` to extract clauses and obligations with page-level evidence, validates cross-field consistency, and routes low-confidence items for human review.

## Public Interfaces (Planned)
- `extract_contract_obligations(tenant_id, contract_id, document_id) -> ExtractionResult`
- `validate_obligation(tenant_id, obligation_id, reviewer_id, decision) -> Obligation`

## Database Ownership
`contracts`, `contract_clauses`, `obligations` (accessed strictly via module repositories; `pgvector` semantic indexing is optional and deferred per ADR-003 until justified).
