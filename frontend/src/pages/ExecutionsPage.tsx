import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { ExecutionRecord, ExecutionVerificationResponse } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function ExecutionsPage() {
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);
  const [verification, setVerification] = useState<ExecutionVerificationResponse | null>(null);
  const [reconcileTarget, setReconcileTarget] = useState<ExecutionRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const ex = await s5Api.listExecutions();
      setExecutions(ex.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load execution records.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const inspectVerification = async (executionId: string) => {
    setError(null);
    try {
      const res = await s5Api.getExecutionVerification(executionId);
      setVerification(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load verification records.");
    }
  };

  const handleReconcile = async (payloadJson: string) => {
    if (!reconcileTarget) return;
    setError(null);
    setSuccess(null);
    try {
      const parsed = JSON.parse(payloadJson || "{}") as Record<string, unknown>;
      const res = await s5Api.reconcileExecution(reconcileTarget.id, parsed);
      setSuccess(`Reconciliation completed via read-back: ${res.verification_status}`);
      await loadAll();
      await inspectVerification(reconcileTarget.id);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
            ? err.message
            : "Reconciliation failed.",
      );
    } finally {
      setReconcileTarget(null);
    }
  };

  if (loading) return <LoadingState label="Loading execution records..." />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Executions &amp; Verification</h1>
          <p className="page-subtitle">
            Execution status and independent read-back verification status are tracked separately.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Execution Gateway Ledger ({executions.length})</h2>
        </div>
        {executions.length === 0 ? (
          <EmptyState
            title="No execution records"
            description="Actions authorized with an Ed25519 token and executed through the Phase 8 Execution Gateway appear here."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Action &amp; Adapter</th>
                  <th>Execution Status</th>
                  <th>Verification Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {executions.map((ex) => (
                  <tr key={ex.id}>
                    <td>
                      <strong>{ex.action_type}</strong>
                      <div className="mono">
                        {ex.adapter_name} — {ex.resource_type}/{ex.resource_id}
                      </div>
                    </td>
                    <td>
                      <StatusBadge value={ex.status} />
                    </td>
                    <td>
                      <StatusBadge value={ex.verification_status} />
                    </td>
                    <td style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => void inspectVerification(ex.id)}
                      >
                        Read-Back Evidence
                      </button>
                      {ex.status === "UNKNOWN" && (
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          onClick={() => setReconcileTarget(ex)}
                        >
                          Reconcile (Read-Back)
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {verification && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Verification Evidence — {verification.execution_id}</h2>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <StatusBadge value={verification.execution_status} />
              <StatusBadge value={verification.verification_status} />
            </div>
          </div>
          {verification.records.length === 0 ? (
            <p style={{ color: "var(--text-muted)", margin: 0 }}>
              No read-back verification records yet.
            </p>
          ) : (
            verification.records.map((r) => (
              <div key={r.id} className="doc-page-box">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <span>
                    <StatusBadge value={r.verification_status} />{" "}
                    <span className="mono">{r.verification_method}</span>
                  </span>
                  <span className="mono">{r.verified_at}</span>
                </div>
                <pre className="doc-page-text">
                  {JSON.stringify(
                    { readback: r.readback_json, evidence: r.evidence_json },
                    null,
                    2,
                  )}
                </pre>
              </div>
            ))
          )}
        </div>
      )}

      <ConfirmDialog
        open={reconcileTarget !== null}
        title="Reconcile UNKNOWN Execution"
        description="Reconcile via adapter read-back ONLY (never re-executes the action). Provide the original expected payload JSON."
        confirmLabel="Run Read-Back Reconciliation"
        requireComment
        commentLabel="Expected Payload JSON"
        onConfirm={(jsonStr) => void handleReconcile(jsonStr)}
        onCancel={() => setReconcileTarget(null)}
      />
    </>
  );
}
