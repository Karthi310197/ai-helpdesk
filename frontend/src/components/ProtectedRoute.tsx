import { Navigate, Outlet } from "react-router-dom";
import { useAuth } from "../auth-context";

export default function ProtectedRoute() {
  const { user, loading } = useAuth();
  if (loading) return <p className="muted container">Loading…</p>;
  return user ? <Outlet /> : <Navigate to="/login" replace />;
}
