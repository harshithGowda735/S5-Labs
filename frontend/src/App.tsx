import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth/AuthContext";
import { AppLayout } from "./components/AppLayout";
import { ApprovalsPage } from "./pages/ApprovalsPage";
import { AuditTrailPage } from "./pages/AuditTrailPage";
import { ContractsPage } from "./pages/ContractsPage";
import { DecisionsPage } from "./pages/DecisionsPage";
import { ExecutionsPage } from "./pages/ExecutionsPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PoliciesPage } from "./pages/PoliciesPage";
import { SpendUsagePage } from "./pages/SpendUsagePage";
import { VendorsPage } from "./pages/VendorsPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";

export function AppRoutes() {
  const { isAuthenticated } = useAuth();

  if (!isAuthenticated) {
    return <LoginPage />;
  }

  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/contracts" element={<ContractsPage />} />
        <Route path="/vendors" element={<VendorsPage />} />
        <Route path="/spend-usage" element={<SpendUsagePage />} />
        <Route path="/policies" element={<PoliciesPage />} />
        <Route path="/workflows" element={<WorkflowsPage />} />
        <Route path="/decisions" element={<DecisionsPage />} />
        <Route path="/approvals" element={<ApprovalsPage />} />
        <Route path="/executions" element={<ExecutionsPage />} />
        <Route path="/audit" element={<AuditTrailPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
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
