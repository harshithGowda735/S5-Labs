import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { Vendor, Workflow, WorkflowDetailResponse, WorkflowType } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function WorkflowsPage() {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [detail, setDetail] = useState<WorkflowDetailResponse | null>(null);
  const [workflowType, setWorkflowType] = useState<WorkflowType>("CONTRACT_ANALYSIS");
  const [vendorId, setVendorId] = useState("");
  const [targetSeats, setTargetSeats] = useState("");
  const [observedUptime, setObservedUptime] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [cancelTargetId, setCancelTargetId] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [w, v] = await Promise.all([s5Api.listWorkflows(), s5Api.listVendors()]);
      setWorkflows(w.items);
      setVendors(v.vendors);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load workflows.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const inspectWorkflow = async (workflowId: string) => {
    setError(null);
    try {
      const res = await s5Api.getWorkflow(workflowId);
      setDetail(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to inspect workflow.");
    }
  };

  const handleStart = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const inputParams: Record<string, unknown> = {};
      if (workflowType === "USAGE_ANALYSIS" && targetSeats.trim()) {
        inputParams.target_seats = Number(targetSeats);
      }
      if (workflowType === "SLA_ANALYSIS" && observedUptime.trim()) {
        inputParams.observed_uptime_pct = Number(observedUptime);
      }
      const idemKey = `ui-wf-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const wf = await s5Api.startWorkflow(
        {
          workflow_type: workflowType,
          vendor_id: vendorId || undefined,
          input_parameters: inputParams,
        },
        idemKey,
      );
      setSuccess(`Workflow ${wf.workflow_type} reached '${wf.current_node}' (${wf.status}).`);
      await loadAll();
      await inspectWorkflow(wf.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to start workflow.");
    } finally {
      setBusy(false);
    }
  };

  const handleResume = async (workflowId: string) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const wf = await s5Api.resumeWorkflow(workflowId);
      setSuccess(`Workflow resumed -> ${wf.status}.`);
      await loadAll();
      await inspectWorkflow(wf.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to resume workflow.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!cancelTargetId) return;
    setError(null);
    setSuccess(null);
    try {
      const wf = await s5Api.cancelWorkflow(cancelTargetId);
      setSuccess(`Workflow ${wf.id} cancelled.`);
      await loadAll();
      await inspectWorkflow(wf.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to cancel workflow.");
    } finally {
      setCancelTargetId(null);
    }
  };

  if (loading) return <LoadingState label="Loading AI workflows..." />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">AI Workflows (LangGraph)</h1>
          <p className="page-subtitle">
            Bounded analytical workflows. Agents propose actions and gather evidence; they never
            authorize or execute financial changes.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Initiate Workflow</h2>
        </div>
        <form onSubmit={(e) => void handleStart(e)} className="form-row">
          <div className="field">
            <label htmlFor="wf-type">Workflow Type</label>
            <select
              id="wf-type"
              value={workflowType}
              onChange={(e) => setWorkflowType(e.target.value as WorkflowType)}
            >
              <option value="CONTRACT_ANALYSIS">CONTRACT_ANALYSIS</option>
              <option value="SPEND_ANALYSIS">SPEND_ANALYSIS</option>
              <option value="USAGE_ANALYSIS">USAGE_ANALYSIS</option>
              <option value="RENEWAL_ANALYSIS">RENEWAL_ANALYSIS</option>
              <option value="SLA_ANALYSIS">SLA_ANALYSIS</option>
              <option value="FULL_GOVERNANCE_REVIEW">FULL_GOVERNANCE_REVIEW</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="wf-vendor">Vendor</label>
            <select id="wf-vendor" value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
              <option value="">Select vendor...</option>
              {vendors.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
          {workflowType === "USAGE_ANALYSIS" && (
            <div className="field">
              <label htmlFor="wf-seats">Proposed Target Seats (optional)</label>
              <input
                id="wf-seats"
                type="number"
                value={targetSeats}
                onChange={(e) => setTargetSeats(e.target.value)}
                placeholder="e.g. 22"
              />
            </div>
          )}
          {workflowType === "SLA_ANALYSIS" && (
            <div className="field">
              <label htmlFor="wf-uptime">Observed Uptime %</label>
              <input
                id="wf-uptime"
                type="number"
                step="0.01"
                value={observedUptime}
                onChange={(e) => setObservedUptime(e.target.value)}
                placeholder="e.g. 99.5"
              />
            </div>
          )}
          <button type="submit" className="btn btn-primary" disabled={busy}>
            Run Workflow
          </button>
        </form>
      </div>

      {workflows.length === 0 ? (
        <EmptyState
          title="No workflows executed"
          description="Initiate a bounded LangGraph workflow above to inspect agent results, checkpoints, and policy routing."
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Workflow Runs ({workflows.length})</h2>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Workflow</th>
                  <th>Status</th>
                  <th>Node</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {workflows.map((w) => (
                  <tr key={w.id}>
                    <td>
                      <strong>{w.workflow_type}</strong>
                      <div className="mono" style={{ color: "var(--text-muted)" }}>
                        {w.id}
                      </div>
                    </td>
                    <td>
                      <StatusBadge value={w.status} />
                    </td>
                    <td className="mono">{w.current_node ?? "-"}</td>
                    <td style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => void inspectWorkflow(w.id)}
                      >
                        Inspect
                      </button>
                      {w.status !== "COMPLETED" && w.status !== "CANCELLED" && (
                        <>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            disabled={busy}
                            onClick={() => void handleResume(w.id)}
                          >
                            Resume
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            disabled={busy}
                            onClick={() => setCancelTargetId(w.id)}
                          >
                            Cancel
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {detail && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">
              Workflow Detail — {detail.workflow.workflow_type} ({detail.checkpoint_count}{" "}
              checkpoint(s))
            </h2>
            <StatusBadge value={detail.workflow.status} />
          </div>
          {detail.workflow.error_message && (
            <div className="banner banner-error" style={{ marginBottom: "1rem" }}>
              {detail.workflow.error_code}: {detail.workflow.error_message}
            </div>
          )}
          <h3>Agent Activity ({detail.agent_tasks.length})</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Attempt</th>
                  <th>Status</th>
                  <th>Confidence</th>
                  <th>Findings, Missing Info &amp; Evidence</th>
                </tr>
              </thead>
              <tbody>
                {detail.agent_tasks.map((t) => (
                  <tr key={t.id}>
                    <td className="mono">{t.agent_id}</td>
                    <td>#{t.attempt_number}</td>
                    <td>
                      <StatusBadge value={t.status} />
                    </td>
                    <td>{(t.confidence * 100).toFixed(0)}%</td>
                    <td>
                      <div>{t.warnings_json.join("; ") || "Validated evidence complete"}</div>
                      <div className="mono" style={{ color: "var(--text-muted)" }}>
                        Result: {JSON.stringify(t.result_json)}
                      </div>
                      <div className="mono" style={{ color: "var(--text-muted)" }}>
                        Evidence refs: {t.evidence_references_json.length} | Unapproved proposals:{" "}
                        {t.proposed_actions_json.length}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={cancelTargetId !== null}
        title="Cancel Workflow"
        description="Cancel this non-terminal LangGraph workflow? This transition cannot be undone."
        confirmLabel="Cancel Workflow"
        danger
        onConfirm={() => void handleCancel()}
        onCancel={() => setCancelTargetId(null)}
      />
    </>
  );
}
