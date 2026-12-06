import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { PolicyDecision, PolicyOutcome, Vendor } from "../api/types";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function DecisionsPage() {
  const [decisions, setDecisions] = useState<PolicyDecision[]>([]);
  const [selectedDecision, setSelectedDecision] = useState<PolicyDecision | null>(null);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [outcomeFilter, setOutcomeFilter] = useState<string>("ALL");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [actionType, setActionType] = useState<
    "SEAT_MODIFICATION" | "INVOICE_PAYMENT" | "RENEWAL_NOTICE" | "SLA_CREDIT_CLAIM"
  >("SEAT_MODIFICATION");
  const [evalVendorId, setEvalVendorId] = useState("");
  const [resourceId, setResourceId] = useState("sub-1");
  const [targetSeats, setTargetSeats] = useState("22");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [d, v] = await Promise.all([s5Api.listDecisions(), s5Api.listVendors()]);
      setDecisions(d.decisions);
      setVendors(v.vendors);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load policy decisions.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleEvaluate = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const dec = await s5Api.evaluatePolicyDecision({
        actor_id: "console_user",
        actor_type: "USER",
        action_type: actionType,
        vendor_id: evalVendorId || undefined,
        resource_type: actionType === "SEAT_MODIFICATION" ? "subscription" : "contract",
        resource_id: resourceId.trim() || "sub-1",
        proposed_parameters:
          actionType === "SEAT_MODIFICATION" ? { target_seats: Number(targetSeats) } : {},
      });
      setSuccess(`Policy decision recorded: ${dec.outcome}`);
      setSelectedDecision(dec);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Policy evaluation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateApproval = async (decisionId: string) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await s5Api.createApproval(decisionId, "Opened from Policy Decisions view");
      setSuccess(`Approval request ${res.approval.id} opened (PENDING).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to open approval request.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState label="Loading deterministic policy decisions..." />;

  const filtered =
    outcomeFilter === "ALL"
      ? decisions
      : decisions.filter((d) => d.outcome === (outcomeFilter as PolicyOutcome));

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Policy Decisions</h1>
          <p className="page-subtitle">
            Authoritative deterministic outcomes (ALLOW, STEP_UP, RETRIEVE_MORE, BLOCK) evaluated
            against active policy versions.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Evaluate Proposed Action</h2>
        </div>
        <form onSubmit={(e) => void handleEvaluate(e)} className="form-row">
          <div className="field">
            <label htmlFor="eval-action">Action Type</label>
            <select
              id="eval-action"
              value={actionType}
              onChange={(e) =>
                setActionType(
                  e.target.value as
                    "SEAT_MODIFICATION" | "INVOICE_PAYMENT" | "RENEWAL_NOTICE" | "SLA_CREDIT_CLAIM",
                )
              }
            >
              <option value="SEAT_MODIFICATION">SEAT_MODIFICATION</option>
              <option value="INVOICE_PAYMENT">INVOICE_PAYMENT</option>
              <option value="RENEWAL_NOTICE">RENEWAL_NOTICE</option>
              <option value="SLA_CREDIT_CLAIM">SLA_CREDIT_CLAIM</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="eval-vendor">Vendor</label>
            <select
              id="eval-vendor"
              value={evalVendorId}
              onChange={(e) => setEvalVendorId(e.target.value)}
            >
              <option value="">All / Tenant-wide</option>
              {vendors.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="eval-res">Resource ID</label>
            <input
              id="eval-res"
              value={resourceId}
              onChange={(e) => setResourceId(e.target.value)}
            />
          </div>
          {actionType === "SEAT_MODIFICATION" && (
            <div className="field">
              <label htmlFor="eval-seats">Target Seats</label>
              <input
                id="eval-seats"
                type="number"
                value={targetSeats}
                onChange={(e) => setTargetSeats(e.target.value)}
              />
            </div>
          )}
          <button type="submit" className="btn btn-primary" disabled={busy}>
            Evaluate Decision
          </button>
        </form>
      </div>

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Decision Ledger ({filtered.length})</h2>
          <div className="field" style={{ maxWidth: "180px" }}>
            <select
              aria-label="Filter decisions by outcome"
              value={outcomeFilter}
              onChange={(e) => setOutcomeFilter(e.target.value)}
            >
              <option value="ALL">All Outcomes</option>
              <option value="ALLOW">ALLOW</option>
              <option value="STEP_UP">STEP_UP</option>
              <option value="RETRIEVE_MORE">RETRIEVE_MORE</option>
              <option value="BLOCK">BLOCK</option>
            </select>
          </div>
        </div>
        {filtered.length === 0 ? (
          <EmptyState
            title="No policy decisions found"
            description="Evaluate a proposed action above or run a LangGraph workflow with a proposed action."
          />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Outcome</th>
                  <th>Action &amp; Resource</th>
                  <th>Reason Codes</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <StatusBadge value={d.outcome} />
                    </td>
                    <td>
                      <strong>{d.action_type}</strong>
                      <div className="mono">
                        {d.resource_type}/{d.resource_id}
                      </div>
                    </td>
                    <td className="mono">{d.reason_codes.join(", ")}</td>
                    <td style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap" }}>
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => setSelectedDecision(d)}
                      >
                        Detail
                      </button>
                      {d.outcome === "STEP_UP" && (
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          disabled={busy}
                          onClick={() => void handleCreateApproval(d.id)}
                        >
                          Request Approval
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

      {selectedDecision && (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Decision Detail</h2>
            <StatusBadge value={selectedDecision.outcome} />
          </div>
          <p className="mono">
            Decision ID: {selectedDecision.id} | Input Digest: {selectedDecision.input_digest}
          </p>
          <div className="grid-2">
            <div>
              <h3>Matched Policies ({selectedDecision.evaluated_policies.length})</h3>
              <pre className="doc-page-text">
                {JSON.stringify(selectedDecision.evaluated_policies, null, 2)}
              </pre>
            </div>
            <div>
              <h3>Supporting Evidence ({selectedDecision.evidence_references.length})</h3>
              <pre className="doc-page-text">
                {JSON.stringify(selectedDecision.evidence_references, null, 2)}
              </pre>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
