import { Link, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth-context";

export default function Layout() {
  const { user, isStaff, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">
          AI Helpdesk
        </Link>
        <nav>
          <Link to="/">{isStaff ? "Queue" : "My tickets"}</Link>
          <Link to="/tickets/new">New ticket</Link>
          <Link to="/help">Get help</Link>
          <Link to="/profile">Profile</Link>
          {isStaff && <Link to="/dashboard">Dashboard</Link>}
          {isStaff && <Link to="/problems">Problems</Link>}
          {isStaff && <Link to="/changes">Changes</Link>}
        </nav>
        <div className="spacer" />
        <span className="muted">
          {user?.name} ({user?.role})
        </span>
        <button
          className="secondary"
          onClick={() => {
            logout();
            navigate("/login");
          }}
        >
          Log out
        </button>
      </header>
      <main className="container">
        <Outlet />
      </main>
    </>
  );
}
