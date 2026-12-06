import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ErrorBanner } from "../components/StatePanel";

export function LoginPage() {
  const { signIn, isAuthenticating, authError } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [showWorkspaceField, setShowWorkspaceField] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await signIn(email, password, showWorkspaceField ? tenantSlug : undefined);
  };

  return (
    <div className="login-page">
      <div className="card login-card">
        <div style={{ marginBottom: "1.25rem" }}>
          <div
            style={{
              fontSize: "0.75rem",
              fontWeight: 600,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              color: "var(--brand-secondary, #39785C)",
              marginBottom: "0.35rem",
            }}
          >
            S5-Labs Control Plane
          </div>
          <h1 style={{ margin: 0, fontSize: "1.4rem" }}>Sign in to your workspace</h1>
          <p style={{ color: "var(--text-muted)", fontSize: "0.9rem", marginTop: "0.45rem" }}>
            Access tokens are held in memory only and rotated automatically via secure HttpOnly
            sessions.
          </p>
        </div>

        <ErrorBanner message={authError} />

        <form onSubmit={(e) => void handleSubmit(e)} style={{ marginTop: "1rem" }}>
          <div className="field" style={{ marginBottom: "0.9rem" }}>
            <label htmlFor="login-email">Work email</label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="finance@company.com"
              required
            />
          </div>

          <div className="field" style={{ marginBottom: "0.9rem" }}>
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              required
            />
          </div>

          {showWorkspaceField ? (
            <div className="field" style={{ marginBottom: "1rem" }}>
              <label htmlFor="login-tenant-slug">Workspace slug (optional)</label>
              <input
                id="login-tenant-slug"
                type="text"
                autoComplete="organization"
                value={tenantSlug}
                onChange={(e) => setTenantSlug(e.target.value)}
                placeholder="acme-corp"
              />
            </div>
          ) : (
            <div style={{ marginBottom: "1rem" }}>
              <button
                type="button"
                className="btn btn-sm"
                style={{
                  background: "transparent",
                  border: "none",
                  padding: 0,
                  color: "var(--brand-secondary, #39785C)",
                  textDecoration: "underline",
                  cursor: "pointer",
                  fontSize: "0.82rem",
                }}
                onClick={() => setShowWorkspaceField(true)}
              >
                Specify workspace slug
              </button>
            </div>
          )}

          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: "100%" }}
            disabled={isAuthenticating}
          >
            {isAuthenticating ? "Signing in..." : "Sign in"}
          </button>
        </form>
        <div
          style={{
            marginTop: "1rem",
            paddingTop: "0.9rem",
            borderTop: "1px solid var(--border)",
            fontSize: "0.82rem",
          }}
        >
          <Link to="/" style={{ color: "var(--secondary-green)", textDecoration: "none" }}>
            ← Back to S5-Labs overview
          </Link>
        </div>
      </div>
    </div>
  );
}
