import { useState } from "react";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  danger?: boolean;
  requireComment?: boolean;
  commentLabel?: string;
  onConfirm: (comment: string) => void | Promise<void>;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  danger = false,
  requireComment = false,
  commentLabel = "Review comment / rationale",
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);

  if (!open) return null;

  const canConfirm = !requireComment || comment.trim().length > 0;

  const handleConfirm = async () => {
    setBusy(true);
    try {
      await onConfirm(comment.trim());
      setComment("");
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = () => {
    setComment("");
    onCancel();
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <div className="modal-card">
        <h3 id="confirm-title" style={{ marginTop: 0 }}>
          {title}
        </h3>
        <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>{description}</p>
        {requireComment && (
          <div className="field" style={{ marginBottom: "1rem" }}>
            <label htmlFor="confirm-comment">{commentLabel}</label>
            <textarea
              id="confirm-comment"
              rows={3}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="Enter required audit rationale..."
            />
          </div>
        )}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
          <button type="button" className="btn" onClick={handleCancel} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={`btn ${danger ? "btn-danger" : "btn-primary"}`}
            disabled={!canConfirm || busy}
            onClick={() => void handleConfirm()}
          >
            {busy ? "Processing..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
