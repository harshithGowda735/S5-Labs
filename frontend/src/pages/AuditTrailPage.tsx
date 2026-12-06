import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type {
  AuditChainVerifyResponse,
  AuditEvent,
  EvidenceLineageResponse,
  ExecutionRecord,
} from "../api/types";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function AuditTrailPage() {
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [executions, setExecutions] = useState<ExecutionRecord[]>([]);
  const [chainResult, setChainResult] = useState<AuditChainVerifyResponse | null>(null);
  const [lineage, setLineage] = useState<EvidenceLineageResponse | null>(null);
  const [selectedExecId, setSelectedExecId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [au, ex] = await Promise.all([s5Api.listAuditEvents(), s5Api.listExecutions()]);
      setAuditEvents(au.items);
      setExecutions(ex.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load audit ledger.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleVerifyChain = async () => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await s5Api.verifyAuditChain();
      setChainResult(res);
      setSuccess(
        res.valid
          ? `Audit chain verified (${res.checked_events} event(s)).`
          : `Audit chain tampering detected at seq #${res.failed_seq_num}: ${res.failure_reason}`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to verify audit chain.");
    } finally {
      setBusy(false);
    }
  };

  const handleLoadLineage = async (executionId: string) => {
    if (!executionId) return;
    setSelectedExecId(executionId);
    setError(null);
    try {
      const lin = await s5Api.getEvidenceLineage(executionId);
      setLineage(lin);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load evidence lineage.");
    }
  };

  if (loading) return <LoadingState label="Loading tamper-evident audit ledger..." />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Audit Trail &amp; Evidence Lineage</h1>
          <p className="page-subtitle">
            Append-only SHA-256 hash-chained audit ledger and end-to-end lifecycle traceability.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy}
          onClick={() => void handleVerifyChain()}
        >
          Verify Audit Chain
        </button>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      {chainResult && (
        <div className={`banner ${chainResult.valid ? "banner-success" : "banner-error"}`}>
          Chain Valid: <strong>{String(chainResult.valid)}</strong> | Checked Events:{" "}
          {chainResult.checked_events} | Head Seq: {chainResult.head_seq_num ?? "-"}
          {chainResult.head_event_hash && (
            <span className="mono"> ({chainResult.head_event_hash.slice(0, 16)}...)</span>
          )}
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Evidence Lineage Explorer</h2>
        </div>
        <div className="form-row">
          <div className="field">
            <label htmlFor="lineage-exec">Select Execution</label>
            <select
              id="lineage-exec"
              value={selectedExecId}
              onChange={(e) => void handleLoadLineage(e.target.value)}
            >
              <option value="">Choose an execution record...</option>
              {executions.map((ex) => (
                <option key={ex.id} value={ex.id}>
                  {ex.action_type} — {ex.status} / {ex.verification_status} ({ex.id.slice(0, 8)})
                </option>
              ))}
            </select>
          </div>
        </div>
        {lineage && (
          <div className="grid-2" style={{ marginTop: "1rem" }}>
            <div className="doc-page-box">
              <strong>Lifecycle Chain</strong>
              <ul style={{ margin: "0.5rem 0 0", paddingLeft: "1.2rem" }}>
                <li>Documents: {lineage.documents.length}</li>
                <li>Obligations: {lineage.obligations.length}</li>
                <li>Policies: {lineage.policies.length}</li>
                <li>Decision: {lineage.decision ? String(lineage.decision.outcome) : "None"}</li>
                <li>Approval: {lineage.approval ? String(lineage.approval.status) : "N/A"}</li>
                <li>
                  Token:{" "}
                  {lineage.authorization_token
                    ? String(lineage.authorization_token.status)
                    : "None"}
                </li>
                <li>Verification Records: {lineage.verification_records.length}</li>
              </ul>
            </div>
            <div className="doc-page-box">
              <strong>Linked Audit Events ({lineage.audit_events.length})</strong>
              <pre className="doc-page-text">{JSON.stringify(lineage.audit_events, null, 2)}</pre>
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Hash-Chained Audit Events ({auditEvents.length})</h2>
        </div>
        {auditEvents.length === 0 ? (
          <EmptyState
            title="No audit events recorded"
            description="Token issuance, executions, verifications, and workflows append immutable hash-chained events here."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Seq</th>
                  <th>Event Type</th>
                  <th>Entity</th>
                  <th>Previous Hash</th>
                  <th>Event Hash</th>
                </tr>
              </thead>
              <tbody>
                {auditEvents.map((ev) => (
                  <tr key={ev.id}>
                    <td className="mono">#{ev.seq_num}</td>
                    <td>
                      <StatusBadge value={ev.event_type} />
                    </td>
                    <td className="mono">
                      {ev.entity_type}/{ev.entity_id.slice(0, 8)}...
                    </td>
                    <td className="mono">{ev.prev_hash.slice(0, 12)}...</td>
                    <td className="mono">{ev.event_hash.slice(0, 16)}...</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
