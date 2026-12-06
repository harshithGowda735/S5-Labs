import { apiClient } from "./client";
import type {
  ApprovalDetailResponse,
  ApprovalListResponse,
  AuditChainVerifyResponse,
  AuditEventListResponse,
  AuthenticatedMe,
  ContractObligation,
  DocumentListResponse,
  DocumentPagesResponse,
  DocumentSummary,
  DocumentUploadResponse,
  EvidenceLineageResponse,
  ExecutionListResponse,
  ExecutionVerificationResponse,
  LoginRequest,
  LogoutResponse,
  ObligationListResponse,
  PolicyDecision,
  PolicyDecisionListResponse,
  PolicyListResponse,
  PolicyVersion,
  PolicyVersionListResponse,
  SpendRecordListResponse,
  TenantReconciliationSummary,
  TokenResponse,
  UsageSnapshotListResponse,
  Vendor,
  VendorListResponse,
  VerificationRecord,
  Workflow,
  WorkflowDetailResponse,
  WorkflowListResponse,
  WorkflowType,
} from "./types";

export const s5Api = {
  // Auth
  login: (payload: LoginRequest) =>
    apiClient.request<TokenResponse>("/auth/login", {
      method: "POST",
      body: payload,
      skipAuthRefresh: true,
    }),
  refresh: () =>
    apiClient.request<TokenResponse>("/auth/refresh", {
      method: "POST",
      skipAuthRefresh: true,
    }),
  logout: () =>
    apiClient.request<LogoutResponse>("/auth/logout", {
      method: "POST",
      skipAuthRefresh: true,
    }),
  getMe: (tokenOverride?: string) =>
    apiClient.request<AuthenticatedMe>("/auth/me", { tokenOverride }),

  // Documents & Obligations
  listDocuments: () => apiClient.request<DocumentListResponse>("/documents"),
  uploadDocument: (file: File, vendorId?: string) => {
    const formData = new FormData();
    formData.append("file", file);
    if (vendorId) {
      formData.append("vendor_id", vendorId);
    }
    return apiClient.request<DocumentUploadResponse>("/documents", {
      method: "POST",
      formData,
    });
  },
  getDocument: (documentId: string) =>
    apiClient.request<DocumentSummary>(`/documents/${documentId}`),
  extractDocument: (documentId: string, reprocessOcr = false) =>
    apiClient.request<{ document_id: string; job: unknown }>(
      `/documents/${documentId}/extract?reprocess_ocr=${reprocessOcr}`,
      { method: "POST" },
    ),
  getDocumentPages: (documentId: string) =>
    apiClient.request<DocumentPagesResponse>(`/documents/${documentId}/pages`),
  extractObligations: (documentId: string) =>
    apiClient.request<ObligationListResponse>(`/documents/${documentId}/obligations/extract`, {
      method: "POST",
    }),
  listDocumentObligations: (documentId: string) =>
    apiClient.request<ObligationListResponse>(`/documents/${documentId}/obligations`),
  validateObligation: (
    obligationId: string,
    payload: {
      validation_status: "VALIDATED" | "REJECTED" | "NEEDS_CORRECTION";
      corrected_value?: string;
    },
  ) =>
    apiClient.request<ContractObligation>(`/obligations/${obligationId}/validation`, {
      method: "PATCH",
      body: payload,
    }),

  // Vendors, Spend, Usage, Reconciliation
  listVendors: () => apiClient.request<VendorListResponse>("/vendors"),
  createVendor: (payload: {
    name: string;
    legal_name?: string;
    category?: string;
    external_ref?: string;
  }) => apiClient.request<Vendor>("/vendors", { method: "POST", body: payload }),
  updateVendorStatus: (vendorId: string, status: "ACTIVE" | "INACTIVE" | "ARCHIVED") =>
    apiClient.request<Vendor>(`/vendors/${vendorId}`, { method: "PATCH", body: { status } }),
  listSpendRecords: () => apiClient.request<SpendRecordListResponse>("/spend/records"),
  importSpendCsv: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiClient.request<unknown>("/spend/import", { method: "POST", formData });
  },
  listUsageSnapshots: () => apiClient.request<UsageSnapshotListResponse>("/usage/snapshots"),
  importUsageCsv: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return apiClient.request<unknown>("/usage/import", { method: "POST", formData });
  },
  getReconciliationSummary: () =>
    apiClient.request<TenantReconciliationSummary>("/reconciliation/summary"),

  // Policies & Decisions
  compileObligation: (obligationId: string) =>
    apiClient.request<PolicyVersion>(`/policies/compile/${obligationId}`, { method: "POST" }),
  listPolicies: () => apiClient.request<PolicyListResponse>("/policies"),
  listPolicyVersions: (policyId: string) =>
    apiClient.request<PolicyVersionListResponse>(`/policies/${policyId}/versions`),
  approvePolicyVersion: (policyId: string, versionId: string, reviewNotes?: string) =>
    apiClient.request<PolicyVersion>(`/policies/${policyId}/versions/${versionId}/approve`, {
      method: "POST",
      body: { review_notes: reviewNotes || null },
    }),
  activatePolicyVersion: (policyId: string, versionId: string, reviewNotes?: string) =>
    apiClient.request<PolicyVersion>(`/policies/${policyId}/versions/${versionId}/activate`, {
      method: "POST",
      body: { review_notes: reviewNotes || null },
    }),
  rejectPolicyVersion: (policyId: string, versionId: string, reviewNotes?: string) =>
    apiClient.request<PolicyVersion>(`/policies/${policyId}/versions/${versionId}/reject`, {
      method: "POST",
      body: { review_notes: reviewNotes || null },
    }),
  deactivatePolicy: (policyId: string, reviewNotes?: string) =>
    apiClient.request<unknown>(`/policies/${policyId}/deactivate`, {
      method: "POST",
      body: { review_notes: reviewNotes || null },
    }),
  evaluatePolicyDecision: (payload: {
    actor_id: string;
    actor_type: "USER" | "AGENT" | "SYSTEM";
    action_type:
      | "INVOICE_PAYMENT"
      | "SEAT_MODIFICATION"
      | "RENEWAL_NOTICE"
      | "TERMINATION_NOTICE"
      | "SLA_CREDIT_CLAIM";
    vendor_id?: string;
    resource_type: string;
    resource_id: string;
    proposed_parameters: Record<string, unknown>;
    context_data?: Record<string, unknown>;
  }) => apiClient.request<PolicyDecision>("/policies/evaluate", { method: "POST", body: payload }),
  listDecisions: () => apiClient.request<PolicyDecisionListResponse>("/policies/decisions"),

  // Approvals
  createApproval: (decisionId: string, comment?: string) =>
    apiClient.request<ApprovalDetailResponse>("/approvals", {
      method: "POST",
      body: { decision_id: decisionId, comment: comment || null },
    }),
  listApprovals: () => apiClient.request<ApprovalListResponse>("/approvals"),
  getApproval: (approvalId: string) =>
    apiClient.request<ApprovalDetailResponse>(`/approvals/${approvalId}`),
  approveRequest: (approvalId: string, payloadHash: string, comment: string) =>
    apiClient.request<ApprovalDetailResponse>(`/approvals/${approvalId}/approve`, {
      method: "POST",
      body: { payload_hash: payloadHash, comment },
    }),
  rejectRequest: (approvalId: string, comment: string) =>
    apiClient.request<ApprovalDetailResponse>(`/approvals/${approvalId}/reject`, {
      method: "POST",
      body: { comment },
    }),
  cancelRequest: (approvalId: string, comment?: string) =>
    apiClient.request<ApprovalDetailResponse>(`/approvals/${approvalId}/cancel`, {
      method: "POST",
      body: { comment: comment || null },
    }),

  // Workflows (LangGraph)
  startWorkflow: (
    payload: {
      workflow_type: WorkflowType;
      vendor_id?: string;
      input_parameters?: Record<string, unknown>;
      max_retries?: number;
    },
    idempotencyKey: string,
  ) =>
    apiClient.request<Workflow>("/workflows", {
      method: "POST",
      body: payload,
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  listWorkflows: () => apiClient.request<WorkflowListResponse>("/workflows"),
  getWorkflow: (workflowId: string) =>
    apiClient.request<WorkflowDetailResponse>(`/workflows/${workflowId}`),
  resumeWorkflow: (workflowId: string) =>
    apiClient.request<Workflow>(`/workflows/${workflowId}/resume`, { method: "POST" }),
  cancelWorkflow: (workflowId: string) =>
    apiClient.request<Workflow>(`/workflows/${workflowId}/cancel`, { method: "POST" }),

  // Executions & Audit
  listExecutions: () => apiClient.request<ExecutionListResponse>("/executions"),
  getExecutionVerification: (executionId: string) =>
    apiClient.request<ExecutionVerificationResponse>(`/executions/${executionId}/verification`),
  reconcileExecution: (executionId: string, expectedPayload: Record<string, unknown>) =>
    apiClient.request<VerificationRecord>(`/executions/${executionId}/reconcile`, {
      method: "POST",
      body: expectedPayload,
    }),
  listAuditEvents: () => apiClient.request<AuditEventListResponse>("/audit/events"),
  verifyAuditChain: () =>
    apiClient.request<AuditChainVerifyResponse>("/audit/verify-chain", { method: "POST" }),
  getEvidenceLineage: (executionId: string) =>
    apiClient.request<EvidenceLineageResponse>(`/audit/evidence/${executionId}`),
};
