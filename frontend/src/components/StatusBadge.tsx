const SUCCESS_VALUES = new Set([
  "ALLOW",
  "SUCCEEDED",
  "APPROVED",
  "ACTIVE",
  "VALIDATED",
  "PROVEN",
  "VERIFIED",
  "COMPLETED",
  "EXTRACTED",
  "PASS",
]);

const WARNING_VALUES = new Set([
  "STEP_UP",
  "PENDING",
  "PENDING_REVIEW",
  "PENDING_APPROVAL",
  "AWAITING_APPROVAL",
  "NEEDS_REVIEW",
  "NEEDS_CORRECTION",
  "INCONCLUSIVE",
  "UNKNOWN",
  "RUNNING",
  "ROTATED",
  "WARNING",
]);

const DANGER_VALUES = new Set([
  "BLOCK",
  "FAILED",
  "REJECTED",
  "MISMATCH",
  "EXPIRED",
  "REVOKED",
  "HIGH",
  "CANCELLED",
  "INSUFFICIENT_EVIDENCE",
]);

export function StatusBadge({ value }: { value: string }) {
  const upper = value.toUpperCase();
  let cls = "status-tag";
  if (SUCCESS_VALUES.has(upper)) {
    cls = "status-tag status-success";
  } else if (WARNING_VALUES.has(upper)) {
    cls = "status-tag status-warning";
  } else if (DANGER_VALUES.has(upper)) {
    cls = "status-tag status-danger";
  } else if (upper === "RETRIEVE_MORE" || upper === "INFO" || upper === "ISSUED") {
    cls = "status-tag status-info";
  }
  return <span className={cls}>{value}</span>;
}
