import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth-context";

export default function Layout() {
  const { user, isStaff, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <div className="shell">
      <aside className="sidebar">
        <NavLink to="/" className="sidebar-brand">
          <span className="logo">AI</span> AI Helpdesk
        </NavLink>

        <nav aria-label="Main">
          <p className="nav-title">Work</p>
          <NavLink to="/" end>{isStaff ? "Ticket queue" : "My tickets"}</NavLink>
          <NavLink to="/tickets/new">New ticket</NavLink>
          <NavLink to="/help">Get help</NavLink>

          {isStaff && (
            <>
              <p className="nav-title">Manage</p>
              <NavLink to="/dashboard">Dashboard</NavLink>
              <NavLink to="/problems">Problems</NavLink>
              <NavLink to="/changes">Changes</NavLink>
            </>
          )}
        </nav>

        <div className="sidebar-user">
          <NavLink to="/profile">
            <strong>{user?.name}</strong>
            <small>{user?.role} · Profile</small>
          </NavLink>
          <button
            onClick={() => {
              logout();
              navigate("/login");
            }}
          >
            Log out
          </button>
        </div>
      </aside>

      <main className="content">
        <Outlet />
      </main>
    </div>
  );
}