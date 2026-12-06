import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { ContractObligation, DocumentPage, DocumentSummary, Vendor } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, ErrorBanner, LoadingState, SuccessBanner } from "../components/StatePanel";
import { StatusBadge } from "../components/StatusBadge";

export function ContractsPage() {
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<DocumentSummary | null>(null);
  const [pages, setPages] = useState<DocumentPage[]>([]);
  const [obligations, setObligations] = useState<ContractObligation[]>([]);
  const [correctionDrafts, setCorrectionDrafts] = useState<Record<string, string>>({});
  const [file, setFile] = useState<File | null>(null);
  const [vendorId, setVendorId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [compileTarget, setCompileTarget] = useState<ContractObligation | null>(null);

  const loadBase = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [docRes, venRes] = await Promise.all([s5Api.listDocuments(), s5Api.listVendors()]);
      setDocs(docRes.items);
      setVendors(venRes.vendors);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load contracts.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBase();
  }, [loadBase]);

  const inspectDocument = async (doc: DocumentSummary) => {
    setSelectedDoc(doc);
    setError(null);
    try {
      const [detail, pagesRes, obsRes] = await Promise.all([
        s5Api.getDocument(doc.document_id),
        s5Api.getDocumentPages(doc.document_id),
        s5Api.listDocumentObligations(doc.document_id),
      ]);
      setSelectedDoc(detail);
      setPages(pagesRes.pages);
      setObligations(obsRes.obligations);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to inspect document.");
    }
  };

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await s5Api.uploadDocument(file, vendorId || undefined);
      setSuccess(
        res.deduplicated
          ? `Deduplicated existing PDF (${res.document.original_filename}).`
          : `Uploaded ${res.document.original_filename}.`,
      );
      setFile(null);
      await loadBase();
      await inspectDocument(res.document);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleExtractText = async (docId: string) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await s5Api.extractDocument(docId, false);
      setSuccess("Document text extraction completed.");
      if (selectedDoc) await inspectDocument(selectedDoc);
      await loadBase();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Extraction failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleExtractObligations = async (docId: string) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await s5Api.extractObligations(docId);
      setObligations(res.obligations);
      setSuccess(`Extracted ${res.total} obligation candidate(s).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Obligation extraction failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleValidate = async (
    obligationId: string,
    status: "VALIDATED" | "REJECTED" | "NEEDS_CORRECTION",
    correctedValue?: string,
  ) => {
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await s5Api.validateObligation(obligationId, {
        validation_status: status,
        corrected_value: correctedValue?.trim() || undefined,
      });
      setSuccess(`Obligation marked ${status}.`);
      if (selectedDoc) await inspectDocument(selectedDoc);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Validation update failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleCompile = async () => {
    if (!compileTarget) return;
    setError(null);
    setSuccess(null);
    try {
      const ver = await s5Api.compileObligation(compileTarget.id);
      setSuccess(`Compiled policy version v${ver.version_num} (${ver.policy_type}).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Policy compilation failed.");
    } finally {
      setCompileTarget(null);
    }
  };

  if (loading) return <LoadingState label="Loading contracts..." />;

  return (
    <>
      <div className="page-header">
        <div>
          <h1 className="page-title">Contract Intelligence</h1>
          <p className="page-subtitle">
            Upload vendor PDFs, inspect extracted page provenance, and validate obligations.
          </p>
        </div>
      </div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="card">
        <div className="card-header">
          <h2 className="card-title">Upload Contract PDF</h2>
        </div>
        <form onSubmit={(e) => void handleUpload(e)} className="form-row">
          <div className="field">
            <label htmlFor="contract-file">PDF File</label>
            <input
              id="contract-file"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="contract-vendor">Vendor (optional)</label>
            <select
              id="contract-vendor"
              value={vendorId}
              onChange={(e) => setVendorId(e.target.value)}
            >
              <option value="">Unassigned</option>
              {vendors.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </div>
          <button type="submit" className="btn btn-primary" disabled={busy || !file}>
            Upload PDF
          </button>
        </form>
      </div>

      {docs.length === 0 ? (
        <EmptyState
          title="No contract PDFs uploaded"
          description="Upload a vendor MSA or order form PDF above to begin extraction and obligation review."
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Contract Repository ({docs.length})</h2>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Filename</th>
                  <th>Extraction</th>
                  <th>Pages</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.document_id}>
                    <td>
                      <strong>{d.original_filename}</strong>
                      <div className="mono" style={{ color: "var(--text-muted)" }}>
                        {d.document_id}
                      </div>
                    </td>
                    <td>
                      <StatusBadge value={d.extraction_status} />
                    </td>
                    <td>{d.page_count}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        onClick={() => void inspectDocument(d)}
                      >
                        Open Workspace
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectedDoc && (
        <div className="workspace-split">
          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Document Pages ({pages.length})</h2>
                <div className="mono" style={{ color: "var(--text-muted)" }}>
                  {selectedDoc.original_filename}
                </div>
              </div>
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() => void handleExtractText(selectedDoc.document_id)}
              >
                Extract Text / OCR
              </button>
            </div>
            {pages.length === 0 ? (
              <p style={{ color: "var(--text-muted)", margin: 0 }}>
                No extracted pages yet. Run Text / OCR extraction.
              </p>
            ) : (
              pages.map((p) => (
                <div key={p.id} className="doc-page-box">
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <strong>Page {p.page_number}</strong>
                    <span>
                      <span className="mono">{p.extraction_method}</span>{" "}
                      <StatusBadge value={p.quality_status} />
                    </span>
                  </div>
                  <div className="doc-page-text">{p.extracted_text || "(No text extracted)"}</div>
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Extracted Obligations ({obligations.length})</h2>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={busy}
                onClick={() => void handleExtractObligations(selectedDoc.document_id)}
              >
                Extract Obligations
              </button>
            </div>
            {obligations.length === 0 ? (
              <p style={{ color: "var(--text-muted)", margin: 0 }}>No obligations extracted yet.</p>
            ) : (
              obligations.map((ob) => (
                <div key={ob.id} className="doc-page-box">
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginBottom: "0.4rem",
                    }}
                  >
                    <strong>
                      {ob.obligation_type} <span className="mono">(p.{ob.page_number})</span>
                    </strong>
                    <StatusBadge value={ob.validation_status} />
                  </div>
                  <div style={{ fontSize: "0.86rem", marginBottom: "0.35rem" }}>
                    <strong>Value:</strong> {ob.corrected_value ?? ob.extracted_value ?? "-"} |{" "}
                    <span className="mono">
                      Confidence: {(ob.confidence_score * 100).toFixed(0)}%
                    </span>
                  </div>
                  <div
                    style={{
                      fontSize: "0.8rem",
                      color: "var(--text-muted)",
                      marginBottom: "0.6rem",
                    }}
                  >
                    Evidence: &ldquo;{ob.evidence_text}&rdquo;
                  </div>
                  <div className="form-row" style={{ marginBottom: "0.5rem" }}>
                    <div className="field">
                      <label htmlFor={`corr-${ob.id}`}>Correction (optional)</label>
                      <input
                        id={`corr-${ob.id}`}
                        value={correctionDrafts[ob.id] ?? ""}
                        onChange={(e) =>
                          setCorrectionDrafts((prev) => ({ ...prev, [ob.id]: e.target.value }))
                        }
                        placeholder="Override extracted value..."
                      />
                    </div>
                  </div>
                  <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      disabled={busy}
                      onClick={() =>
                        void handleValidate(ob.id, "VALIDATED", correctionDrafts[ob.id])
                      }
                    >
                      Validate
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() =>
                        void handleValidate(ob.id, "NEEDS_CORRECTION", correctionDrafts[ob.id])
                      }
                    >
                      Needs Correction
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm btn-danger"
                      disabled={busy || ob.validation_status === "REJECTED"}
                      onClick={() => void handleValidate(ob.id, "REJECTED")}
                    >
                      Reject
                    </button>
                    {ob.validation_status === "VALIDATED" && ob.is_active && (
                      <button
                        type="button"
                        className="btn btn-sm btn-secondary"
                        disabled={busy}
                        onClick={() => setCompileTarget(ob)}
                      >
                        Compile Policy
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={compileTarget !== null}
        title="Compile Obligation to Policy"
        description={`Deterministically compile validated obligation ${compileTarget?.obligation_type ?? ""} into a versioned policy (PENDING_APPROVAL)?`}
        confirmLabel="Compile Policy"
        onConfirm={() => void handleCompile()}
        onCancel={() => setCompileTarget(null)}
      />
    </>
  );
}
