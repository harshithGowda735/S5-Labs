import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { AppLayout } from "./components/AppLayout";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { AuditTrailPage } from "./pages/AuditTrailPage";
import { ContractsPage } from "./pages/ContractsPage";
import { DecisionsPage } from "./pages/DecisionsPage";
import { ExecutionsPage } from "./pages/ExecutionsPage";
import { HomePage } from "./pages/HomePage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PoliciesPage } from "./pages/PoliciesPage";
import { SpendUsagePage } from "./pages/SpendUsagePage";
import { VendorsPage } from "./pages/VendorsPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";

function SessionRestoringPanel() {
  return (
    <div className="login-page">
      <div className="card login-card" style={{ textAlign: "center" }}>
        <h1 style={{ marginTop: 0, fontSize: "1.2rem" }}>S5 Financial Control Plane</h1>
        <p style={{ color: "var(--text-muted)", fontSize: "0.9rem", marginBottom: 0 }}>
          Restoring your secure session...
        </p>
      </div>
    </div>
  );
}

function RequireAuth() {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();

  if (isInitializing) {
    return <SessionRestoringPanel />;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  return <AppLayout />;
}

function LoginRoute() {
  const { isAuthenticated, isInitializing } = useAuth();
  const location = useLocation();
  const state = location.state as { from?: string } | null;
  const target = state?.from && state.from !== "/login" ? state.from : "/overview";

  if (isInitializing) {
    return <SessionRestoringPanel />;
  }

  if (isAuthenticated) {
    return <Navigate to={target} replace />;
  }

  return <LoginPage />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route path="/login" element={<LoginRoute />} />
      <Route element={<RequireAuth />}>
        <Route path="/overview" element={<OverviewPage />} />
        <Route path="/app" element={<Navigate to="/overview" replace />} />
        <Route path="/contracts" element={<ContractsPage />} />
        <Route path="/vendors" element={<VendorsPage />} />
        <Route path="/spend-usage" element={<SpendUsagePage />} />
        <Route path="/policies" element={<PoliciesPage />} />
        <Route path="/workflows" element={<WorkflowsPage />} />
        <Route path="/decisions" element={<DecisionsPage />} />
        <Route path="/approvals" element={<ApprovalsPage />} />
        <Route path="/executions" element={<ExecutionsPage />} />
        <Route path="/audit" element={<AuditTrailPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
