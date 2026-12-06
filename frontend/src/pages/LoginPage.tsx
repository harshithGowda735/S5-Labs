import { useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import { ErrorBanner } from "../components/StatePanel";

export function LoginPage() {
  const { signInWithToken, isAuthenticating, authError } = useAuth();
  const [token, setToken] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await signInWithToken(token);
  };

  return (
    <div className="login-page">
      <div className="card login-card">
        <h1 style={{ marginTop: 0, fontSize: "1.35rem" }}>S5 Financial Control Plane</h1>
        <p style={{ color: "var(--text-muted)", fontSize: "0.9rem" }}>
          Sign in with an active tenant-scoped Bearer JWT. Your token is kept in memory only for
          this browser session and verified against <code>/api/v1/auth/me</code>.
        </p>
        <ErrorBanner message={authError} />
        <form onSubmit={(e) => void handleSubmit(e)} style={{ marginTop: "1rem" }}>
          <div className="field" style={{ marginBottom: "1rem" }}>
            <label htmlFor="jwt-input">Bearer Access Token (JWT)</label>
            <textarea
              id="jwt-input"
              rows={4}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
              required
            />
          </div>
          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: "100%" }}
            disabled={isAuthenticating}
          >
            {isAuthenticating ? "Verifying session..." : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}
