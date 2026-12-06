import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { TenantReconciliationSummary, Vendor, VendorReconciliationReport } from "../api/types";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function VendorsPage() {
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [recon, setRecon] = useState<TenantReconciliationSummary | null>(null);
  const [selectedReport, setSelectedReport] = useState<VendorReconciliationReport | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [vendorName, setVendorName] = useState("");
  const [vendorCategory, setVendorCategory] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [v, r] = await Promise.all([s5Api.listVendors(), s5Api.getReconciliationSummary()]);
      setVendors(v.vendors);
      setRecon(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load vendors.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateVendor = async (e: FormEvent) => {
    e.preventDefault();
    if (!vendorName.trim()) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await s5Api.createVendor({
        name: vendorName.trim(),
        category: vendorCategory.trim() || undefined,
      });
      setVendorName("");
      setVendorCategory("");
      setSuccess("Vendor registered.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to register vendor.");
    } finally {
      setBusy(false);
    }
  };

  const handleStatusChange = async (
    vendorId: string,
    nextStatus: "ACTIVE" | "INACTIVE" | "ARCHIVED",
  ) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await s5Api.updateVendorStatus(vendorId, nextStatus);
      setSuccess(`Vendor status updated to ${nextStatus}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update vendor status.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState label="Loading vendors..." />;

  const filtered = vendors.filter((v) => {
    const matchesSearch =
      !search.trim() || v.name.toLowerCase().includes(search.trim().toLowerCase());
    const matchesStatus = statusFilter === "ALL" || v.status === statusFilter;
    return matchesSearch && matchesStatus;
  });

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Vendor Registry</h1>
          <p className="page-subtitle">
            Manage tenant-scoped vendors, lifecycle status, and contract reconciliation posture.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Register Vendor</h2>
        </div>
        <form onSubmit={(e) => void handleCreateVendor(e)} className="form-row">
          <div className="field">
            <label htmlFor="vendor-name">Vendor Name</label>
            <input
              id="vendor-name"
              value={vendorName}
              onChange={(e) => setVendorName(e.target.value)}
              placeholder="Acme Cloud Inc"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="vendor-cat">Category</label>
            <input
              id="vendor-cat"
              value={vendorCategory}
              onChange={(e) => setVendorCategory(e.target.value)}
              placeholder="SaaS"
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            Add Vendor
          </button>
        </form>
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Vendors ({filtered.length})</h2>
          <div className="form-row">
            <div className="field" style={{ minWidth: "160px" }}>
              <input
                aria-label="Filter vendors by name"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search vendor name..."
              />
            </div>
            <div className="field" style={{ minWidth: "130px" }}>
              <select
                aria-label="Filter vendors by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="ALL">All Statuses</option>
                <option value="ACTIVE">ACTIVE</option>
                <option value="INACTIVE">INACTIVE</option>
                <option value="ARCHIVED">ARCHIVED</option>
              </select>
            </div>
          </div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            title="No matching vendors"
            description="Register a vendor above or adjust your search/status filters."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Vendor</th>
                  <th>Category</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((v) => {
                  const rep = recon?.reports.find((r) => r.vendor_id === v.id) ?? null;
                  return (
                    <tr key={v.id}>
                      <td>
                        <strong>{v.name}</strong>
                        <div className="mono" style={{ color: "var(--text-muted)" }}>
                          {v.id}
                        </div>
                      </td>
                      <td>{v.category ?? "-"}</td>
                      <td>
                        <StatusBadge value={v.status} />
                      </td>
                      <td style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                        {rep && (
                          <button
                            type="button"
                            className="btn btn-sm btn-secondary"
                            onClick={() => setSelectedReport(rep)}
                          >
                            Reconciliation
                          </button>
                        )}
                        {v.status !== "INACTIVE" && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={busy}
                            onClick={() => void handleStatusChange(v.id, "INACTIVE")}
                          >
                            Set Inactive
                          </button>
                        )}
                        {v.status !== "ACTIVE" && (
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={busy}
                            onClick={() => void handleStatusChange(v.id, "ACTIVE")}
                          >
                            Activate
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedReport && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Reconciliation Detail — {selectedReport.vendor_name}</h2>
            <StatusBadge value={selectedReport.contract_authority_status} />
          </div>
          <p style={{ fontSize: "0.85rem", color: "var(--text-muted)" }}>
            Validated obligations: {selectedReport.validated_obligations_count} | Ignored
            unvalidated: {selectedReport.unvalidated_obligations_ignored_count}
          </p>
          {selectedReport.findings.length === 0 ? (
            <p style={{ margin: 0, color: "var(--text-muted)" }}>No discrepancies detected.</p>
          ) : (
            selectedReport.findings.map((f, idx) => (
              <div key={idx} className="doc-page-box">
                <StatusBadge value={f.severity} /> <strong>{f.code}</strong>: {f.message}
              </div>
            ))
          )}
        </div>
      )}
    </>
  );
}
