import { Link, NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import {
  IconAudit,
  IconBuilding,
  IconCheck,
  IconDocument,
  IconLedger,
  IconOverview,
  IconPlay,
  IconScale,
  IconShield,
  IconWorkflow,
} from "./Icons";

const NAV_ITEMS = [
  { to: "/overview", label: "Overview", end: true, icon: <IconOverview /> },
  { to: "/contracts", label: "Contracts", icon: <IconDocument /> },
  { to: "/vendors", label: "Vendors", icon: <IconBuilding /> },
  { to: "/spend-usage", label: "Spend & Usage", icon: <IconLedger /> },
  { to: "/policies", label: "Policies", icon: <IconShield /> },
  { to: "/workflows", label: "AI Workflows", icon: <IconWorkflow /> },
  { to: "/decisions", label: "Decisions", icon: <IconScale /> },
  { to: "/approvals", label: "Approvals", icon: <IconCheck /> },
  { to: "/executions", label: "Executions", icon: <IconPlay /> },
  { to: "/audit", label: "Audit Trail", icon: <IconAudit /> },
];

export function AppLayout() {
  const { user, signOut } = useAuth();

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary navigation">
        <div>
          <div className="brand-title">S5-Labs</div>
          <div className="brand-sub">Financial Control Plane</div>
        </div>
        <nav className="nav-list">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
            >
              {item.icon}
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        {user && (
          <div className="sidebar-footer">
            <div style={{ fontWeight: 600, color: "#ffffff" }}>{user.tenant_name}</div>
            <div style={{ color: "#a8c5a5" }}>{user.email}</div>
            <div className="mono" style={{ color: "#a8c5a5", marginTop: "0.25rem" }}>
              Tenant {user.tenant_id.slice(0, 8)}
            </div>
          </div>
        )}
      </aside>
      <div className="main-area">
        <header className="topbar">
          <div>
            <strong>{user?.tenant_name}</strong>{" "}
            <span className="mono" style={{ color: "var(--text-muted)" }}>
              ({user?.tenant_slug})
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
            <span style={{ fontSize: "0.84rem", color: "var(--text-muted)" }}>
              {user?.full_name}
            </span>
            <Link to="/" className="btn btn-sm">
              Website
            </Link>
            <button type="button" className="btn btn-sm" onClick={signOut}>
              Sign out
            </button>
          </div>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
