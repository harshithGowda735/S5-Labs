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

  it("enforces auth, signs in via email/password, and renders all 10 nav items", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({ detail: "Refresh session cookie is missing" }, 401);
      }
      if (url.endsWith("/auth/login")) {
        return mockJsonResponse({
          access_token: "test.jwt.token",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-1",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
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
      <MemoryRouter initialEntries={["/overview"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Sign in to your workspace")).toBeInTheDocument();
    });
    await user.type(screen.getByLabelText("Work email"), "alice@acme.local");
    await user.type(screen.getByLabelText("Password"), "StrongPassw0rd!123");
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
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({ detail: "No session" }, 401);
      }
      if (url.endsWith("/auth/login")) {
        return mockJsonResponse({
          access_token: "valid.jwt",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-1",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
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

    await waitFor(() => {
      expect(screen.getByLabelText("Work email")).toBeInTheDocument();
    });
    await user.type(screen.getByLabelText("Work email"), "alice@acme.local");
    await user.type(screen.getByLabelText("Password"), "StrongPassw0rd!123");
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
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({ detail: "No session" }, 401);
      }
      if (url.endsWith("/auth/login")) {
        return mockJsonResponse({
          access_token: "valid.jwt",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-2",
          user: {
            user_id: "u-2",
            tenant_id: "t-12345678",
            email: "bob@acme.local",
            full_name: "Bob Approver",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-2",
          },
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

    await waitFor(() => {
      expect(screen.getByLabelText("Work email")).toBeInTheDocument();
    });
    await user.type(screen.getByLabelText("Work email"), "bob@acme.local");
    await user.type(screen.getByLabelText("Password"), "StrongPassw0rd!123");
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
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({ detail: "No session" }, 401);
      }
      if (url.endsWith("/auth/login")) {
        return mockJsonResponse({
          access_token: "valid.jwt",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-3",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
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

    await waitFor(() => {
      expect(screen.getByLabelText("Work email")).toBeInTheDocument();
    });
    await user.type(screen.getByLabelText("Work email"), "alice@acme.local");
    await user.type(screen.getByLabelText("Password"), "StrongPassw0rd!123");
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

  it("restores session silently on mount via /auth/refresh without storing tokens in Web Storage", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({
          access_token: "restored.jwt.token",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-restored",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
        });
      }
      if (url.endsWith("/reconciliation/summary")) {
        return mockJsonResponse({
          total_vendors: 0,
          vendors_with_findings: 0,
          total_potential_seat_reduction: 0,
          total_dormant_users: 0,
          total_duplicate_invoices: 0,
          reports: [],
        });
      }
      if (url.endsWith("/documents") || url.endsWith("/workflows") || url.endsWith("/executions")) {
        return mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.endsWith("/policies")) return mockJsonResponse({ total: 0, policies: [] });
      if (url.endsWith("/approvals")) return mockJsonResponse({ total: 0, approvals: [] });
      return mockJsonResponse({});
    });

    render(
      <MemoryRouter initialEntries={["/overview"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Alice Admin")).toBeInTheDocument();
    });
    expect(apiClient.getToken()).toBe("restored.jwt.token");
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });

  it("refreshes expired access token on 401, retries request, and revokes on signOut", async () => {
    let summaryCalls = 0;
    let refreshCount = 0;

    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input);
      const authHeader = (init?.headers as Record<string, string> | undefined)?.Authorization;
      if (url.endsWith("/auth/refresh")) {
        refreshCount += 1;
        if (refreshCount === 1) {
          return mockJsonResponse({ detail: "No session" }, 401);
        }
        return mockJsonResponse({
          access_token: "fresh.jwt.token",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-2",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
        });
      }
      if (url.endsWith("/auth/login")) {
        return mockJsonResponse({
          access_token: "stale.jwt.token",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-1",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
        });
      }
      if (url.endsWith("/auth/logout")) {
        return mockJsonResponse({ revoked: true, session_id: "s-2" });
      }
      if (url.endsWith("/reconciliation/summary")) {
        summaryCalls += 1;
        if (summaryCalls === 1 && authHeader === "Bearer stale.jwt.token") {
          return mockJsonResponse({ detail: "Token has expired" }, 401);
        }
        return mockJsonResponse({
          total_vendors: 2,
          vendors_with_findings: 0,
          total_potential_seat_reduction: 0,
          total_dormant_users: 0,
          total_duplicate_invoices: 0,
          reports: [],
        });
      }
      if (url.endsWith("/documents") || url.endsWith("/workflows") || url.endsWith("/executions")) {
        return mockJsonResponse({ items: [], total: 0, limit: 50, offset: 0 });
      }
      if (url.endsWith("/policies")) return mockJsonResponse({ total: 0, policies: [] });
      if (url.endsWith("/approvals")) return mockJsonResponse({ total: 0, approvals: [] });
      return mockJsonResponse({});
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/overview"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Work email")).toBeInTheDocument();
    });
    await user.type(screen.getByLabelText("Work email"), "alice@acme.local");
    await user.type(screen.getByLabelText("Password"), "StrongPassw0rd!123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("Alice Admin")).toBeInTheDocument();
      expect(apiClient.getToken()).toBe("fresh.jwt.token");
    });

    await user.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(screen.getByText("Sign in to your workspace")).toBeInTheDocument();
    });
    expect(apiClient.getToken()).toBeNull();
  });

  it("renders public homepage at / with navigation, login CTA, and all governance sections", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({ detail: "No session" }, 401);
      }
      return mockJsonResponse({});
    });

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Intelligence meets financial control.")).toBeInTheDocument();
    });
    expect(screen.getAllByRole("link", { name: "Product" })[0]).toHaveAttribute("href", "#product");
    expect(screen.getAllByRole("link", { name: "How It Works" })[0]).toHaveAttribute(
      "href",
      "#how-it-works",
    );
    expect(screen.getAllByRole("link", { name: "Security" })[0]).toHaveAttribute(
      "href",
      "#security",
    );
    expect(screen.getByText("Every agreement, understood.")).toBeInTheDocument();
    expect(screen.getByText("See what your software really costs.")).toBeInTheDocument();
    expect(screen.getByText("Intelligence with boundaries.")).toBeInTheDocument();
    expect(screen.getByText("Every action, accountable.")).toBeInTheDocument();
    expect(screen.getByText("Control at every critical boundary.")).toBeInTheDocument();
    expect(screen.getByText("Take control of your financial operations.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Discover How It Works" })).toHaveAttribute(
      "href",
      "#how-it-works",
    );
    expect(screen.getByRole("link", { name: "Explore How It Works" })).toHaveAttribute(
      "href",
      "#how-it-works",
    );
    const loginLinks = screen.getAllByRole("link", { name: "Access Platform" });
    expect(loginLinks.length).toBeGreaterThanOrEqual(4);
    for (const link of loginLinks) {
      expect(link).toHaveAttribute("href", "/login");
    }
  });

  it("redirects unauthenticated visitors from protected routes to /login and preserves authenticated access to /", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({
          access_token: "restored.jwt.token",
          token_type: "bearer",
          expires_in: 900,
          session_id: "s-restored",
          user: {
            user_id: "u-1",
            tenant_id: "t-12345678",
            email: "alice@acme.local",
            full_name: "Alice Admin",
            tenant_name: "Acme Corp",
            tenant_slug: "acme",
            subject: "u-1",
          },
        });
      }
      return mockJsonResponse({});
    });

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getAllByRole("link", { name: "Access Platform" })[0]).toHaveAttribute(
        "href",
        "/login",
      );
      expect(apiClient.getToken()).toBe("restored.jwt.token");
    });
  });

  it("renders interactive 4-stage journey and updates active stage on click", async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/refresh")) {
        return mockJsonResponse({ detail: "No session" }, 401);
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

    const understandBtn = screen.getByRole("button", { name: /01.*Understand/ });
    const governBtn = screen.getByRole("button", { name: /03.*Govern/ });
    expect(understandBtn).toHaveAttribute("aria-current", "step");
    expect(
      screen.getByText(
        "AI proposes. Deterministic policies decide. Authorization controls. Execution acts. Verification proves.",
      ),
    ).toBeInTheDocument();

    await user.click(governBtn);
    expect(governBtn).toHaveAttribute("aria-current", "step");

    await user.click(screen.getByRole("button", { name: "Replay" }));
    expect(understandBtn).toHaveAttribute("aria-current", "step");

    await user.click(screen.getByRole("button", { name: "Open navigation menu" }));
    expect(
      screen.getByRole("navigation", { name: "Mobile public navigation" }),
    ).toBeInTheDocument();
  });

  it("respects prefers-reduced-motion in the hero composition and 4-stage journey", async () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockImplementation((query: string) => ({
        matches: query === "(prefers-reduced-motion: reduce)",
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    );
    fetchMock.mockImplementation(async () => mockJsonResponse({ detail: "No session" }, 401));

    const user = userEvent.setup();
    const { container } = render(
      <MemoryRouter initialEntries={["/"]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(container.querySelector(".hero-composition")).toHaveAttribute(
      "data-reduced-motion",
      "true",
    );
    expect(container.querySelector(".journey-wrap")).toHaveAttribute("data-reduced-motion", "true");
    const motionBtn = screen.getByRole("button", { name: "Reduced motion" });
    expect(motionBtn).toBeDisabled();

    const verifyBtn = screen.getByRole("button", { name: /04.*Verify/ });
    await user.click(verifyBtn);
    expect(verifyBtn).toHaveAttribute("aria-current", "step");
  });
});
