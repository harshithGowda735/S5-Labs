# Ingestion Module (`ingestion`)

## Purpose
Layer 1 entry point responsible for receiving, validating, normalizing, deduplicating, and storing untrusted external data: contracts (PDF/text), invoices, ERP spend, SSO activity, SaaS licenses, and SLA uptime events.

## Public Interfaces (Planned)
- `ingest_contract_document(tenant_id, vendor_id, file_bytes, filename) -> ContractDocument`
- `ingest_invoice_batch(tenant_id, records) -> BatchIngestResult`
- `ingest_sso_events(tenant_id, records) -> BatchIngestResult`
- `ingest_sla_events(tenant_id, records) -> BatchIngestResult`

## Database Ownership
`contract_documents` (`documents`), `document_pages`, `extraction_jobs`, `usage_events`, `sla_events` (write via module repositories); emits normalized events and hybrid PyMuPDF/OCR page metadata to Orchestrator. See [CONTRACT_INGESTION_AND_OCR.md](../../CONTRACT_INGESTION_AND_OCR.md).
