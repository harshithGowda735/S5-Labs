import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { PolicySummary, PolicyVersion } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

type PolicyAction =
  | { type: "approve"; policyId: string; versionId: string }
  | { type: "activate"; policyId: string; versionId: string }
  | { type: "reject"; policyId: string; versionId: string }
  | { type: "deactivate"; policyId: string };

export function PoliciesPage() {
  const [policies, setPolicies] = useState<PolicySummary[]>([]);
  const [versions, setVersions] = useState<PolicyVersion[]>([]);
  const [selectedPolicy, setSelectedPolicy] = useState<PolicySummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<PolicyAction | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const p = await s5Api.listPolicies();
      setPolicies(p.policies);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load compiled policies.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const inspectPolicy = async (pol: PolicySummary) => {
    setSelectedPolicy(pol);
    try {
      const res = await s5Api.listPolicyVersions(pol.id);
      setVersions(res.versions);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load policy versions.");
    }
  };

  const executePendingAction = async (comment: string) => {
    if (!pendingAction) return;
    setError(null);
    setSuccess(null);
    try {
      if (pendingAction.type === "approve") {
        await s5Api.approvePolicyVersion(pendingAction.policyId, pendingAction.versionId, comment);
        setSuccess("Policy version approved.");
      } else if (pendingAction.type === "activate") {
        await s5Api.activatePolicyVersion(pendingAction.policyId, pendingAction.versionId, comment);
        setSuccess("Policy version activated.");
      } else if (pendingAction.type === "reject") {
        await s5Api.rejectPolicyVersion(pendingAction.policyId, pendingAction.versionId, comment);
        setSuccess("Policy version rejected.");
      } else {
        await s5Api.deactivatePolicy(pendingAction.policyId, comment);
        setSuccess("Policy deactivated.");
      }
      await loadAll();
      if (selectedPolicy) await inspectPolicy(selectedPolicy);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Policy lifecycle action failed.");
    } finally {
      setPendingAction(null);
    }
  };

  if (loading) return <LoadingState label="Loading compiled policies..." />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Compiled Policies</h1>
          <p className="page-subtitle">
            Deterministic policy rules compiled from validated obligations, with immutable version
            lifecycle.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Policy Registry ({policies.length})</h2>
        </div>
        {policies.length === 0 ? (
          <EmptyState
            title="No compiled policies"
            description="Validate an extracted contractual obligation in Contracts and compile it to create a policy."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Policy Type</th>
                  <th>Version</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {policies.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <strong>{p.policy_type}</strong>
                      <div className="mono" style={{ color: "var(--text-muted)" }}>
                        {p.policy_key}
                      </div>
                    </td>
                    <td>v{p.latest_version_num}</td>
                    <td>
                      <StatusBadge value={p.status} />
                    </td>
                    <td style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => void inspectPolicy(p)}
                      >
                        Versions &amp; Sources
                      </button>
                      {p.status === "ACTIVE" && (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={() => setPendingAction({ type: "deactivate", policyId: p.id })}
                        >
                          Deactivate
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

      {selectedPolicy && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Version History — {selectedPolicy.policy_type}</h2>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Status</th>
                  <th>Contractual Source</th>
                  <th>Parameters</th>
                  <th>Lifecycle</th>
                </tr>
              </thead>
              <tbody>
                {versions.map((v) => (
                  <tr key={v.id}>
                    <td>v{v.version_num}</td>
                    <td>
                      <StatusBadge value={v.status} />
                    </td>
                    <td className="mono">
                      Doc {v.source_document_id.slice(0, 8)} (p.{v.source_page_number})
                    </td>
                    <td className="mono">{JSON.stringify(v.parameters_json)}</td>
                    <td style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                      {v.status === "PENDING_APPROVAL" && (
                        <>
                          <button
                            type="button"
                            className="btn btn-sm btn-primary"
                            onClick={() =>
                              setPendingAction({
                                type: "approve",
                                policyId: v.policy_id,
                                versionId: v.id,
                              })
                            }
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() =>
                              setPendingAction({
                                type: "reject",
                                policyId: v.policy_id,
                                versionId: v.id,
                              })
                            }
                          >
                            Reject
                          </button>
                        </>
                      )}
                      {v.status === "APPROVED" && (
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          onClick={() =>
                            setPendingAction({
                              type: "activate",
                              policyId: v.policy_id,
                              versionId: v.id,
                            })
                          }
                        >
                          Activate
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={pendingAction !== null}
        title={`Confirm Policy ${pendingAction?.type ?? ""}`}
        description="This policy lifecycle transition is immutable and governs all subsequent deterministic policy evaluations."
        confirmLabel="Confirm"
        danger={pendingAction?.type === "reject" || pendingAction?.type === "deactivate"}
        onConfirm={(comment) => void executePendingAction(comment)}
        onCancel={() => setPendingAction(null)}
      />
    </>
  );
}
