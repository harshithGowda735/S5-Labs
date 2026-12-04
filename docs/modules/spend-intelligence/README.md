# Spend Intelligence Module (`spend-intelligence`)

## Purpose
Matches vendor invoices and ERP spending against active contracts, detects duplicate invoices via normalized fingerprints, and flags statistical spending anomalies.

## Public Interfaces (Planned)
- `reconcile_invoice(tenant_id, invoice_id) -> InvoiceMatchResult`
- `detect_spend_anomalies(tenant_id, vendor_id, lookback_months) -> AnomalyReport`

## Database Ownership
`invoices`.
