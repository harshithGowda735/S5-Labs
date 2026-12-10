/** Typed API contracts matching the FastAPI backend Pydantic v2 schemas. */

export interface ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  correlation_id?: string;
}

export interface AuthenticatedMe {
  user_id: string;
  tenant_id: string;
  email: string;
  full_name: string;
  tenant_name: string;
  tenant_slug: string;
  subject: string;
}

export interface LoginRequest {
  email: string;
  password: string;
  tenant_slug?: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  session_id: string;
  user: AuthenticatedMe;
}

export interface LogoutResponse {
  revoked: boolean;
  session_id?: string | null;
}

export interface ExtractionJobSummary {
  id: string;
  status: string;
  ocr_pages_count: number;
  failed_pages_count: number;
  error_code?: string | null;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface DocumentSummary {
  document_id: string;
  tenant_id: string;
  vendor_id?: string | null;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  storage_backend: string;
  extraction_status: string;
  page_count: number;
  latest_job?: ExtractionJobSummary | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  items: DocumentSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface DocumentUploadResponse {
  document: DocumentSummary;
  job: ExtractionJobSummary;
  deduplicated: boolean;
}

export interface DocumentPage {
  id: string;
  document_id: string;
  page_number: number;
  extraction_method: string;
  embedded_text: string;
  ocr_text?: string | null;
  extracted_text: string;
  character_count: number;
  extraction_status: string;
  quality_status: string;
  ocr_required: boolean;
  confidence_score?: number | null;
  warnings: string[];
  processed_at: string;
}

export interface DocumentPagesResponse {
  document_id: string;
  total_pages: number;
  pages: DocumentPage[];
}

export interface ContractObligation {
  id: string;
  tenant_id: string;
  document_id: string;
  document_page_id: string;
  extraction_run_id: string;
  obligation_type: string;
  extracted_value: string | null;
  corrected_value: string | null;
  normalized_value: Record<string, unknown> | null;
  source_attribution: string;
  page_number: number;
  evidence_text: string;
  confidence_score: number;
  validation_status: "PENDING_REVIEW" | "VALIDATED" | "REJECTED" | "NEEDS_CORRECTION";
  is_active: boolean;
  warnings: string[];
  created_at: string;
}

export interface ObligationListResponse {
  document_id: string;
  total: number;
  obligations: ContractObligation[];
}

export interface Vendor {
  id: string;
  tenant_id: string;
  name: string;
  legal_name?: string | null;
  external_ref?: string | null;
  category?: string | null;
  status: "ACTIVE" | "INACTIVE" | "ARCHIVED";
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface VendorListResponse {
  total: number;
  vendors: Vendor[];
}

export interface SpendRecord {
  id: string;
  tenant_id: string;
  vendor_id: string;
  invoice_number: string;
  amount_minor: number;
  currency: string;
  invoice_date: string;
  due_date?: string | null;
  payment_status: string;
  is_potential_duplicate: boolean;
}

export interface SpendRecordListResponse {
  total: number;
  records: SpendRecord[];
}

export interface UsageSnapshot {
  id: string;
  tenant_id: string;
  vendor_id: string;
  product_name: string;
  purchased_seats: number;
  assigned_seats: number;
  active_users: number;
  dormant_users: number;
  snapshot_date: string;
}

export interface UsageSnapshotListResponse {
  total: number;
  snapshots: UsageSnapshot[];
}

export interface ReconciliationFinding {
  code: string;
  severity: "INFO" | "WARNING" | "HIGH";
  category: "SPEND" | "USAGE" | "CONTRACT" | "VENDOR";
  message: string;
  details: Record<string, unknown>;
}

export interface LicenseReconciliationItem {
  product_name: string;
  snapshot_date: string;
  purchased_seats: number;
  assigned_seats: number;
  active_users: number;
  dormant_users: number;
  unassigned_seats: number;
  contractual_min_seats?: number | null;
  contractual_purchased_seats?: number | null;
  effective_seat_floor: number;
  potential_seat_reduction: number;
  utilization_pct: number;
  savings_status: string;
  confirmed_savings_minor?: number | null;
}

export interface SpendCurrencySummary {
  currency: string;
  total_spend_minor: number;
  invoice_count: number;
  duplicate_invoice_count: number;
  contractual_value_minor?: number | null;
  variance_minor?: number | null;
}

export interface VendorReconciliationReport {
  vendor_id: string;
  vendor_name: string;
  vendor_status: string;
  contract_authority_status: string;
  validated_obligations_count: number;
  unvalidated_obligations_ignored_count: number;
  spend_by_currency: SpendCurrencySummary[];
  license_reconciliations: LicenseReconciliationItem[];
  findings: ReconciliationFinding[];
  generated_at: string;
}

export interface TenantReconciliationSummary {
  total_vendors: number;
  vendors_with_findings: number;
  total_potential_seat_reduction: number;
  total_dormant_users: number;
  total_duplicate_invoices: number;
  reports: VendorReconciliationReport[];
}

export interface PolicySummary {
  id: string;
  tenant_id: string;
  vendor_id?: string | null;
  policy_type: string;
  policy_key: string;
  status: string;
  active_version_id?: string | null;
  latest_version_num: number;
  created_at: string;
  updated_at: string;
}

export interface PolicyListResponse {
  total: number;
  policies: PolicySummary[];
}

export interface PolicyVersion {
  id: string;
  tenant_id: string;
  policy_id: string;
  version_num: number;
  source_obligation_id: string;
  source_document_id: string;
  source_page_number: number;
  vendor_id?: string | null;
  policy_type: string;
  status: string;
  parameters_json: Record<string, unknown>;
  compiled_at: string;
  approved_at?: string | null;
  activated_at?: string | null;
  deactivated_at?: string | null;
  review_notes?: string | null;
}

export interface PolicyVersionListResponse {
  policy_id: string;
  total: number;
  versions: PolicyVersion[];
}

export type PolicyOutcome = "ALLOW" | "STEP_UP" | "RETRIEVE_MORE" | "BLOCK";

export interface PolicyDecision {
  id: string;
  tenant_id: string;
  vendor_id?: string | null;
  actor_id: string;
  actor_type: string;
  action_type: string;
  resource_type: string;
  resource_id: string;
  input_digest: string;
  outcome: PolicyOutcome;
  reason_codes: string[];
  evaluated_policies: Array<Record<string, unknown>>;
  matched_conditions: Array<Record<string, unknown>>;
  evidence_references: Array<Record<string, unknown>>;
  evaluated_at: string;
}

export interface PolicyDecisionListResponse {
  total: number;
  decisions: PolicyDecision[];
}

export interface ApprovalRequest {
  id: string;
  tenant_id: string;
  decision_id: string;
  vendor_id?: string | null;
  requester_user_id: string;
  actor_id: string;
  action_type: string;
  resource_type: string;
  resource_id: string;
  payload_hash: string;
  proposed_action: Record<string, unknown>;
  evaluated_policies: Array<Record<string, unknown>>;
  evidence_references: Array<Record<string, unknown>>;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED" | "CANCELLED";
  expires_at: string;
  decided_by_user_id?: string | null;
  decided_at?: string | null;
  decision_comment?: string | null;
  created_at: string;
}

export interface ApprovalListResponse {
  total: number;
  approvals: ApprovalRequest[];
}

export interface ApprovalEvent {
  id: string;
  approval_id: string;
  decision_id: string;
  event_type: string;
  actor_user_id: string;
  comment?: string | null;
  payload_hash: string;
  occurred_at: string;
}

export interface ApprovalDetailResponse {
  approval: ApprovalRequest;
  events: ApprovalEvent[];
}

export type WorkflowType =
  | "CONTRACT_ANALYSIS"
  | "SPEND_ANALYSIS"
  | "USAGE_ANALYSIS"
  | "RENEWAL_ANALYSIS"
  | "SLA_ANALYSIS"
  | "FULL_GOVERNANCE_REVIEW";

export interface Workflow {
  id: string;
  tenant_id: string;
  vendor_id?: string | null;
  workflow_type: WorkflowType;
  status: string;
  current_node?: string | null;
  idempotency_key: string;
  correlation_id: string;
  state_json: Record<string, unknown>;
  proposed_actions_json: Array<Record<string, unknown>>;
  policy_decision_id?: string | null;
  approval_id?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface WorkflowListResponse {
  items: Workflow[];
  total: number;
  limit: number;
  offset: number;
}

export interface AgentTask {
  id: string;
  agent_id: string;
  status: string;
  result_json: Record<string, unknown>;
  evidence_references_json: Array<Record<string, unknown>>;
  warnings_json: string[];
  proposed_actions_json: Array<Record<string, unknown>>;
  confidence: number;
  attempt_number: number;
  executed_at: string;
}

export interface WorkflowDetailResponse {
  workflow: Workflow;
  agent_tasks: AgentTask[];
  checkpoint_count: number;
}

export interface ExecutionRecord {
  id: string;
  tenant_id: string;
  authorization_id: string;
  decision_id: string;
  approval_id?: string | null;
  vendor_id?: string | null;
  idempotency_key: string;
  actor_id: string;
  action_type: string;
  resource_type: string;
  resource_id: string;
  payload_hash: string;
  adapter_name: string;
  external_reference?: string | null;
  status: "PENDING" | "RUNNING" | "SUCCEEDED" | "FAILED" | "UNKNOWN";
  verification_status: string;
  result_metadata_json: Record<string, unknown>;
  error_code?: string | null;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface ExecutionListResponse {
  items: ExecutionRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface VerificationRecord {
  id: string;
  execution_id: string;
  adapter_name: string;
  verification_method: string;
  verification_status: string;
  readback_json: Record<string, unknown>;
  evidence_json: Record<string, unknown>;
  mismatch_details?: string | null;
  verified_by_actor_id?: string | null;
  verified_at: string;
}

export interface ExecutionVerificationResponse {
  execution_id: string;
  execution_status: string;
  verification_status: string;
  records: VerificationRecord[];
}

export interface AuditEvent {
  id: string;
  tenant_id: string;
  seq_num: number;
  actor_id: string;
  event_type: string;
  entity_type: string;
  entity_id: string;
  payload_json: Record<string, unknown>;
  payload_hash: string;
  prev_hash: string;
  event_hash: string;
  occurred_at: string;
}

export interface AuditEventListResponse {
  items: AuditEvent[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditChainVerifyResponse {
  valid: boolean;
  checked_events: number;
  head_seq_num?: number | null;
  head_event_hash?: string | null;
  failure_reason?: string | null;
  failed_seq_num?: number | null;
}

export interface EvidenceLineageResponse {
  execution: Record<string, unknown>;
  verification_records: Array<Record<string, unknown>>;
  authorization_token: Record<string, unknown> | null;
  approval: Record<string, unknown> | null;
  decision: Record<string, unknown> | null;
  policies: Array<Record<string, unknown>>;
  obligations: Array<Record<string, unknown>>;
  documents: Array<Record<string, unknown>>;
  audit_events: AuditEvent[];
}
