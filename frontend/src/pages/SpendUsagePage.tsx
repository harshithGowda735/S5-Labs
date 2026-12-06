import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { SpendRecord, TenantReconciliationSummary, UsageSnapshot } from "../api/types";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function SpendUsagePage() {
  const [spends, setSpends] = useState<SpendRecord[]>([]);
  const [usages, setUsages] = useState<UsageSnapshot[]>([]);
  const [recon, setRecon] = useState<TenantReconciliationSummary | null>(null);
  const [dupOnly, setDupOnly] = useState(false);
  const [spendFile, setSpendFile] = useState<File | null>(null);
  const [usageFile, setUsageFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [s, u, r] = await Promise.all([
        s5Api.listSpendRecords(),
        s5Api.listUsageSnapshots(),
        s5Api.getReconciliationSummary(),
      ]);
      setSpends(s.records);
      setUsages(u.snapshots);
      setRecon(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load spend and usage data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleImportSpend = async (e: FormEvent) => {
    e.preventDefault();
    if (!spendFile) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await s5Api.importSpendCsv(spendFile);
      setSpendFile(null);
      setSuccess("Spend CSV imported.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Spend CSV import failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleImportUsage = async (e: FormEvent) => {
    e.preventDefault();
    if (!usageFile) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await s5Api.importUsageCsv(usageFile);
      setUsageFile(null);
      setSuccess("Usage CSV imported.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Usage CSV import failed.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState label="Loading spend, usage, and reconciliation..." />;

  const visibleSpends = dupOnly ? spends.filter((s) => s.is_potential_duplicate) : spends;
  const licenseItems = recon?.reports.flatMap((r) => r.license_reconciliations) ?? [];

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Spend &amp; Usage Intelligence</h1>
          <p className="page-subtitle">
            Import invoices and seat telemetry, inspect duplicates, and evaluate license savings.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Import Spend CSV</h2>
          </div>
          <form onSubmit={(e) => void handleImportSpend(e)} className="form-row">
            <div className="field">
              <label htmlFor="spend-csv">Invoice CSV File</label>
              <input
                id="spend-csv"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setSpendFile(e.target.files?.[0] ?? null)}
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={busy || !spendFile}>
              Import Spend
            </button>
          </form>
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Import Usage CSV</h2>
          </div>
          <form onSubmit={(e) => void handleImportUsage(e)} className="form-row">
            <div className="field">
              <label htmlFor="usage-csv">Seat Utilization CSV</label>
              <input
                id="usage-csv"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setUsageFile(e.target.files?.[0] ?? null)}
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={busy || !usageFile}>
              Import Usage
            </button>
          </form>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">License Reconciliation &amp; Potential Savings</h2>
        </div>
        {licenseItems.length === 0 ? (
          <EmptyState
            title="No license reconciliations"
            description="Import usage snapshots and validate seat obligations to compute safe seat reductions."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Purchased / Active</th>
                  <th>Contract Floor</th>
                  <th>Reducible Seats</th>
                  <th>Utilization</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {licenseItems.map((lic, idx) => (
                  <tr key={`${lic.product_name}-${idx}`}>
                    <td>
                      <strong>{lic.product_name}</strong>
                      <div className="mono">{lic.snapshot_date}</div>
                    </td>
                    <td>
                      {lic.purchased_seats} / {lic.active_users}
                    </td>
                    <td>{lic.effective_seat_floor}</td>
                    <td>
                      <strong>{lic.potential_seat_reduction}</strong>
                    </td>
                    <td>{lic.utilization_pct.toFixed(1)}%</td>
                    <td>
                      <StatusBadge value={lic.savings_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Spend Records ({visibleSpends.length})</h2>
            <label style={{ fontSize: "0.82rem", display: "flex", gap: "0.35rem" }}>
              <input
                type="checkbox"
                checked={dupOnly}
                onChange={(e) => setDupOnly(e.target.checked)}
              />
              Duplicates only
            </label>
          </div>
          {visibleSpends.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>
              No spend records matching filter.
            </p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Invoice</th>
                    <th>Amount</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleSpends.map((s) => (
                    <tr key={s.id}>
                      <td>
                        {s.invoice_number}
                        <div className="mono">{s.invoice_date}</div>
                      </td>
                      <td>
                        {(s.amount_minor / 100).toFixed(2)} {s.currency}
                      </td>
                      <td>
                        <StatusBadge value={s.payment_status} />{" "}
                        {s.is_potential_duplicate && <StatusBadge value="WARNING" />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Usage Snapshots ({usages.length})</h2>
          </div>
          {usages.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>No usage snapshots imported.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Purchased / Assigned / Active</th>
                    <th>Date</th>
                  </tr>
                </thead>
                <tbody>
                  {usages.map((u) => (
                    <tr key={u.id}>
                      <td>{u.product_name}</td>
                      <td>
                        {u.purchased_seats} / {u.assigned_seats} / {u.active_users}
                      </td>
                      <td className="mono">{u.snapshot_date}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
