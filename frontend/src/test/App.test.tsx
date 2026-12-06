import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { apiClient } from "../api/client";
import { AuthProvider } from "../auth/AuthContext";

function mockJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("S5 Frontend Integration & Design System", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    apiClient.setToken(null);
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("enforces auth, validates JWT via /auth/me, and renders all 10 nav items", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse({
          user_id: "u-1",
          tenant_id: "t-12345678",
          email: "alice@acme.local",
          full_name: "Alice Admin",
          tenant_name: "Acme Corp",
          tenant_slug: "acme",
          subject: "u-1",
        });
      }
      if (url.endsWith("/reconciliation/summary")) {
        return mockJsonResponse({
          total_vendors: 1,
          vendors_with_findings: 0,
          total_potential_seat_reduction: 5,
          total_dormant_users: 2,
          total_duplicate_invoices: 0,
          reports: [],
        });
      }
      if (url.endsWith("/documents")) {
        return mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.endsWith("/policies")) return mockJsonResponse({ total: 0, policies: [] });
      if (url.endsWith("/approvals")) return mockJsonResponse({ total: 0, approvals: [] });
      if (url.endsWith("/workflows")) {
        return mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.endsWith("/executions")) {
        return mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 });
      }
      return mockJsonResponse({});
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(screen.getByText("S5 Financial Control Plane")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Bearer Access Token (JWT)"), "test.jwt.token");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("Alice Admin")).toBeInTheDocument();
    });
    for (const label of [
      "Overview",
      "Contracts",
      "Vendors",
      "Spend & Usage",
      "Policies",
      "AI Workflows",
      "Decisions",
      "Approvals",
      "Executions",
      "Audit Trail",
    ]) {
      expect(screen.getByRole("link", { name: label })).toBeInTheDocument();
    }
    expect(localStorage.length).toBe(0);
  });

  it("supports contract page inspection and obligation validation", async () => {
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse({
          user_id: "u-1",
          tenant_id: "t-12345678",
          email: "alice@acme.local",
          full_name: "Alice Admin",
          tenant_name: "Acme Corp",
          tenant_slug: "acme",
          subject: "u-1",
        });
      }
      if (url.endsWith("/documents")) {
        return mockJsonResponse({
          items: [
            {
              document_id: "doc-1",
              tenant_id: "t-12345678",
              original_filename: "acme-msa.pdf",
              content_type: "application/pdf",
              file_size_bytes: 1024,
              sha256_hash: "h".repeat(64),
              storage_backend: "local",
              extraction_status: "EXTRACTED",
              page_count: 1,
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        });
      }
      if (url.endsWith("/vendors")) return mockJsonResponse({ total: 0, vendors: [] });
      if (url.endsWith("/documents/doc-1")) {
        return mockJsonResponse({
          document_id: "doc-1",
          tenant_id: "t-12345678",
          original_filename: "acme-msa.pdf",
          content_type: "application/pdf",
          file_size_bytes: 1024,
          sha256_hash: "h".repeat(64),
          storage_backend: "local",
          extraction_status: "EXTRACTED",
          page_count: 1,
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        });
      }
      if (url.endsWith("/documents/doc-1/pages")) {
        return mockJsonResponse({
          document_id: "doc-1",
          total_pages: 1,
          pages: [
            {
              id: "pg-1",
              document_id: "doc-1",
              page_number: 1,
              extraction_method: "DIRECT_TEXT",
              embedded_text: "Minimum 20 seats.",
              extracted_text: "Minimum 20 seats.",
              character_count: 17,
              extraction_status: "SUCCEEDED",
              quality_status: "PASS",
              ocr_required: false,
              warnings: [],
              processed_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/documents/doc-1/obligations")) {
        return mockJsonResponse({
          document_id: "doc-1",
          total: 1,
          obligations: [
            {
              id: "ob-1",
              tenant_id: "t-12345678",
              document_id: "doc-1",
              document_page_id: "pg-1",
              extraction_run_id: "run-1",
              obligation_type: "MIN_SEAT_COMMITMENT",
              extracted_value: "20 seats",
              corrected_value: null,
              normalized_value: { seats: 20 },
              source_attribution: "EXPLICIT",
              page_number: 1,
              evidence_text: "Minimum 20 seats.",
              confidence_score: 0.98,
              validation_status: "PENDING_REVIEW",
              is_active: true,
              warnings: [],
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/obligations/ob-1/validation") && init?.method === "PATCH") {
        return mockJsonResponse({
          id: "ob-1",
          validation_status: "VALIDATED",
        });
      }
      return mockJsonResponse({});
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/contracts"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("Bearer Access Token (JWT)"), "valid.jwt");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("acme-msa.pdf")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: "Open Workspace" }));

    await waitFor(() => {
      expect(screen.getByText("MIN_SEAT_COMMITMENT")).toBeInTheDocument();
      expect(screen.getByText("Minimum 20 seats.")).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: "Validate" }));
    await waitFor(() => {
      expect(screen.getByText("Obligation marked VALIDATED.")).toBeInTheDocument();
    });
  });

  it("renders decisions (ALLOW/BLOCK) and payload-bound approval confirmation", async () => {
    const payloadHash = "a".repeat(64);
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse({
          user_id: "u-2",
          tenant_id: "t-12345678",
          email: "bob@acme.local",
          full_name: "Bob Approver",
          tenant_name: "Acme Corp",
          tenant_slug: "acme",
          subject: "u-2",
        });
      }
      if (url.endsWith("/policies/decisions")) {
        return mockJsonResponse({
          total: 2,
          decisions: [
            {
              id: "d-1",
              tenant_id: "t-12345678",
              actor_id: "usage_agent",
              actor_type: "AGENT",
              action_type: "SEAT_MODIFICATION",
              resource_type: "subscription",
              resource_id: "sub-1",
              input_digest: "h1",
              outcome: "ALLOW",
              reason_codes: ["WITHIN_CAP"],
              evaluated_policies: [],
              matched_conditions: [],
              evidence_references: [],
              evaluated_at: "2026-12-06T00:00:00Z",
            },
            {
              id: "d-2",
              tenant_id: "t-12345678",
              actor_id: "usage_agent",
              actor_type: "AGENT",
              action_type: "SEAT_MODIFICATION",
              resource_type: "subscription",
              resource_id: "sub-2",
              input_digest: "h2",
              outcome: "BLOCK",
              reason_codes: ["BELOW_MIN_FLOOR"],
              evaluated_policies: [],
              matched_conditions: [],
              evidence_references: [],
              evaluated_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/vendors")) return mockJsonResponse({ total: 0, vendors: [] });
      if (url.endsWith("/approvals")) {
        return mockJsonResponse({
          total: 1,
          approvals: [
            {
              id: "app-1",
              tenant_id: "t-12345678",
              decision_id: "d-3",
              requester_user_id: "u-1",
              actor_id: "usage_agent",
              action_type: "SEAT_MODIFICATION",
              resource_type: "subscription",
              resource_id: "sub-3",
              payload_hash: payloadHash,
              proposed_action: { target_seats: 30 },
              evaluated_policies: [],
              evidence_references: [],
              status: "PENDING",
              expires_at: "2026-12-07T00:00:00Z",
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/approvals/app-1/approve") && init?.method === "POST") {
        const sent = JSON.parse(String(init.body));
        expect(sent.payload_hash).toBe(payloadHash);
        return mockJsonResponse({
          approval: {
            id: "app-1",
            tenant_id: "t-12345678",
            decision_id: "d-3",
            requester_user_id: "u-1",
            actor_id: "usage_agent",
            action_type: "SEAT_MODIFICATION",
            resource_type: "subscription",
            resource_id: "sub-3",
            payload_hash: payloadHash,
            proposed_action: { target_seats: 30 },
            evaluated_policies: [],
            evidence_references: [],
            status: "APPROVED",
            expires_at: "2026-12-07T00:00:00Z",
            created_at: "2026-12-06T00:00:00Z",
          },
          events: [],
        });
      }
      if (url.endsWith("/approvals/app-1")) {
        return mockJsonResponse({
          approval: {
            id: "app-1",
            tenant_id: "t-12345678",
            decision_id: "d-3",
            requester_user_id: "u-1",
            actor_id: "usage_agent",
            action_type: "SEAT_MODIFICATION",
            resource_type: "subscription",
            resource_id: "sub-3",
            payload_hash: payloadHash,
            proposed_action: { target_seats: 30 },
            evaluated_policies: [],
            evidence_references: [],
            status: "APPROVED",
            expires_at: "2026-12-07T00:00:00Z",
            created_at: "2026-12-06T00:00:00Z",
          },
          events: [],
        });
      }
      return mockJsonResponse({});
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/decisions"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("Bearer Access Token (JWT)"), "valid.jwt");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("WITHIN_CAP")).toBeInTheDocument();
      expect(screen.getByText("BELOW_MIN_FLOOR")).toBeInTheDocument();
      expect(screen.getAllByText("ALLOW").length).toBeGreaterThanOrEqual(2);
      expect(screen.getAllByText("BLOCK").length).toBeGreaterThanOrEqual(2);
    });

    await user.click(screen.getByRole("link", { name: "Approvals" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: "Approve" }));
    await user.type(screen.getByLabelText("Review comment / rationale"), "Verified expansion");
    await user.click(screen.getByRole("button", { name: "Confirm Approval" }));

    await waitFor(() => {
      expect(screen.getByText(/APPROVED with payload hash verification/)).toBeInTheDocument();
    });
  });

  it("displays execution status separately from verification and verifies audit trail", async () => {
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return mockJsonResponse({
          user_id: "u-1",
          tenant_id: "t-12345678",
          email: "alice@acme.local",
          full_name: "Alice Admin",
          tenant_name: "Acme Corp",
          tenant_slug: "acme",
          subject: "u-1",
        });
      }
      if (url.endsWith("/executions")) {
        return mockJsonResponse({
          items: [
            {
              id: "ex-1",
              tenant_id: "t-12345678",
              authorization_id: "auth-1",
              decision_id: "dec-1",
              idempotency_key: "k-1",
              actor_id: "usage_agent",
              action_type: "SEAT_MODIFICATION",
              resource_type: "subscription",
              resource_id: "sub-1",
              payload_hash: "b".repeat(64),
              adapter_name: "deterministic_mock_adapter",
              status: "UNKNOWN",
              verification_status: "PENDING",
              result_metadata_json: {},
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
          total: 1,
          limit: 50,
          offset: 0,
        });
      }
      if (url.endsWith("/audit/events")) {
        return mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.endsWith("/audit/verify-chain") && init?.method === "POST") {
        return mockJsonResponse({
          valid: true,
          checked_events: 4,
          head_seq_num: 4,
          head_event_hash: "c".repeat(64),
        });
      }
      return mockJsonResponse({});
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/executions"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("Bearer Access Token (JWT)"), "valid.jwt");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("UNKNOWN")).toBeInTheDocument();
      expect(screen.getByText("PENDING")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("link", { name: "Audit Trail" }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Verify Audit Chain" })).toBeInTheDocument();
    });
    await user.click(screen.getByRole("button", { name: "Verify Audit Chain" }));
    await waitFor(() => {
      expect(screen.getByText(/Audit chain verified \(4 event\(s\)\)/)).toBeInTheDocument();
    });
  });
});
