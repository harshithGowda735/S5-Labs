import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type {
  ApprovalRequest,
  DocumentSummary,
  ExecutionRecord,
  PolicySummary,
  TenantReconciliationSummary,
  Workflow,
} from "../api/types";
import { ErrorBanner, LoadingState } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function OverviewPage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [recon, setRecon] = useState<TenantReconciliationSummary | null>(null);
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [policies, setPolicies] = useState<PolicySummary[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [r, d, p, a, w, ex] = await Promise.all([
          s5Api.getReconciliationSummary(),
          s5Api.listDocuments(),
          s5Api.listPolicies(),
          s5Api.listApprovals(),
          s5Api.listWorkflows(),
          s5Api.listExecutions(),
        ]);
        if (cancelled) return;
        setRecon(r);
        setDocs(d.items);
        setPolicies(p.policies);
        setApprovals(a.approvals);
        setWorkflows(w.items);
        setExecutions(ex.items);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.detail : "Failed to load overview data.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) return <LoadingState label="Loading tenant control plane overview..." />;

  const pendingApprovals = approvals.filter((a) => a.status === "PENDING");
  const activePolicies = policies.filter((p) => p.status === "ACTIVE");
  const exceptions = executions.filter(
    (e) => e.status === "UNKNOWN" || e.status === "FAILED" || e.verification_status === "MISMATCH",
  );

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Control Plane Overview</h1>
          <p className="page-subtitle">
            Live tenant posture across contracts, spend reconciliation, policies, and executions.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />

      <div className="summary-strip">
        <div className="summary-cell">
          <div className="summary-label">Contracts</div>
          <div className="summary-value">{docs.length}</div>
        </div>
        <div className="summary-cell">
          <div className="summary-label">Active Policies</div>
          <div className="summary-value">{activePolicies.length}</div>
        </div>
        <div className="summary-cell">
          <div className="summary-label">Reducible Seats</div>
          <div className="summary-value">{recon?.total_potential_seat_reduction ?? 0}</div>
        </div>
        <div className="summary-cell">
          <div className="summary-label">Pending Approvals</div>
          <div className="summary-value">{pendingApprovals.length}</div>
        </div>
        <div className="summary-cell">
          <div className="summary-label">Operational Exceptions</div>
          <div className="summary-value">{exceptions.length}</div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Vendor Spend &amp; Reconciliation</h2>
            <Link to="/spend-usage">Inspect Spend &amp; Usage</Link>
          </div>
          {!recon || recon.reports.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>No vendor reports available.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Vendor</th>
                    <th>Contract Authority</th>
                    <th>Findings</th>
                  </tr>
                </thead>
                <tbody>
                  {recon.reports.slice(0, 5).map((rep) => (
                    <tr key={rep.vendor_id}>
                      <td>{rep.vendor_name}</td>
                      <td>
                        <StatusBadge value={rep.contract_authority_status} />
                      </td>
                      <td>{rep.findings.length}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Pending Human Approvals</h2>
            <Link to="/approvals">Review Queue</Link>
          </div>
          {pendingApprovals.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>No pending approvals.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Resource</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {pendingApprovals.slice(0, 5).map((a) => (
                    <tr key={a.id}>
                      <td>{a.action_type}</td>
                      <td className="mono">
                        {a.resource_type}/{a.resource_id}
                      </td>
                      <td>
                        <StatusBadge value={a.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Recent AI Workflow Activity</h2>
            <Link to="/workflows">Open Workflows</Link>
          </div>
          {workflows.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>No workflows executed yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Workflow</th>
                    <th>Status</th>
                    <th>Current Node</th>
                  </tr>
                </thead>
                <tbody>
                  {workflows.slice(0, 5).map((w) => (
                    <tr key={w.id}>
                      <td>{w.workflow_type}</td>
                      <td>
                        <StatusBadge value={w.status} />
                      </td>
                      <td className="mono">{w.current_node ?? "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Operational Exceptions</h2>
            <Link to="/executions">Open Executions</Link>
          </div>
          {exceptions.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>
              No UNKNOWN, FAILED, or MISMATCH executions.
            </p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Execution</th>
                    <th>Verification</th>
                  </tr>
                </thead>
                <tbody>
                  {exceptions.slice(0, 5).map((ex) => (
                    <tr key={ex.id}>
                      <td>{ex.action_type}</td>
                      <td>
                        <StatusBadge value={ex.status} />
                      </td>
                      <td>
                        <StatusBadge value={ex.verification_status} />
                      </td>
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
