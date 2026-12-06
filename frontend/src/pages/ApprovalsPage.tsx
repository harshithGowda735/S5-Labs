import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { ApprovalDetailResponse, ApprovalRequest } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

type ApprovalDecisionAction =
  | { type: "approve"; item: ApprovalRequest }
  | { type: "reject"; item: ApprovalRequest }
  | { type: "cancel"; item: ApprovalRequest };

export function ApprovalsPage() {
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [detail, setDetail] = useState<ApprovalDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<ApprovalDecisionAction | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await s5Api.listApprovals();
      setApprovals(res.approvals);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load approval queue.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const inspectApproval = async (id: string) => {
    setError(null);
    try {
      const res = await s5Api.getApproval(id);
      setDetail(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load approval detail.");
    }
  };

  const handleConfirm = async (comment: string) => {
    if (!pendingAction) return;
    setError(null);
    setSuccess(null);
    try {
      const { type, item } = pendingAction;
      if (type === "approve") {
        await s5Api.approveRequest(item.id, item.payload_hash, comment);
        setSuccess(`Approval ${item.id} APPROVED with payload hash verification.`);
      } else if (type === "reject") {
        await s5Api.rejectRequest(item.id, comment);
        setSuccess(`Approval ${item.id} REJECTED.`);
      } else {
        await s5Api.cancelRequest(item.id, comment || undefined);
        setSuccess(`Approval ${item.id} CANCELLED.`);
      }
      await loadAll();
      await inspectApproval(item.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Approval action failed.");
    } finally {
      setPendingAction(null);
    }
  };

  if (loading) return <LoadingState label="Loading human approval queue..." />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Human Approvals</h1>
          <p className="page-subtitle">
            Payload-bound review for STEP_UP policy decisions. Self-approval is prohibited by the
            backend.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      {approvals.length === 0 ? (
        <EmptyState
          title="No approval requests"
          description="STEP_UP policy decisions from Decisions or AI Workflows appear here for payload-bound human review."
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Approval Queue ({approvals.length})</h2>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Action &amp; Resource</th>
                  <th>Payload SHA-256</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {approvals.map((a) => (
                  <tr key={a.id}>
                    <td>
                      <strong>{a.action_type}</strong>
                      <div className="mono">
                        {a.resource_type}/{a.resource_id}
                      </div>
                    </td>
                    <td className="mono">{a.payload_hash.slice(0, 16)}...</td>
                    <td>
                      <StatusBadge value={a.status} />
                    </td>
                    <td style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => void inspectApproval(a.id)}
                      >
                        Inspect
                      </button>
                      {a.status === "PENDING" && (
                        <>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() => setPendingAction({ type: "approve", item: a })}
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() => setPendingAction({ type: "reject", item: a })}
                          >
                            Reject
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => setPendingAction({ type: "cancel", item: a })}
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
            <h2 className="card-title">Approval Detail &amp; Evidence</h2>
            <StatusBadge value={detail.approval.status} />
          </div>
          <p className="mono" style={{ wordBreak: "break-all" }}>
            Payload SHA-256: {detail.approval.payload_hash}
          </p>
          <div className="grid-2" style={{ marginBottom: "1rem" }}>
            <div>
              <h3>Proposed Action</h3>
              <pre className="doc-page-text">
                {JSON.stringify(detail.approval.proposed_action, null, 2)}
              </pre>
            </div>
            <div>
              <h3>Evaluated Policies &amp; Evidence</h3>
              <pre className="doc-page-text">
                {JSON.stringify(
                  {
                    policies: detail.approval.evaluated_policies,
                    evidence: detail.approval.evidence_references,
                  },
                  null,
                  2,
                )}
              </pre>
            </div>
          </div>
          <h3>Approval History ({detail.events.length})</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Event</th>
                  <th>Comment</th>
                  <th>Occurred At</th>
                </tr>
              </thead>
              <tbody>
                {detail.events.map((ev) => (
                  <tr key={ev.id}>
                    <td>
                      <StatusBadge value={ev.event_type} />
                    </td>
                    <td>{ev.comment ?? "-"}</td>
                    <td className="mono">{ev.occurred_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={pendingAction !== null}
        title={`Confirm ${pendingAction?.type.toUpperCase() ?? ""} Approval Request`}
        description={
          pendingAction?.type === "approve"
            ? `Approve ${pendingAction.item.action_type} bound to SHA-256 ${pendingAction.item.payload_hash.slice(0, 16)}...? Self-approval is blocked by the backend.`
            : `Confirm ${pendingAction?.type ?? ""} on ${pendingAction?.item.action_type ?? ""}?`
        }
        confirmLabel={
          pendingAction?.type === "approve"
            ? "Confirm Approval"
            : pendingAction?.type === "reject"
              ? "Confirm Rejection"
              : "Confirm Cancel"
        }
        danger={pendingAction?.type !== "approve"}
        requireComment={pendingAction?.type !== "cancel"}
        onConfirm={(comment) => void handleConfirm(comment)}
        onCancel={() => setPendingAction(null)}
      />
    </>
  );
}
