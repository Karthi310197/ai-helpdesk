import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api, CHANGE_STATUS_LABELS, type Change } from "../api";
import { useAuth } from "../auth-context";

export default function ChangeList() {
  const { isStaff } = useAuth();
  const navigate = useNavigate();
  const [status, setStatus] = useState("");
  const [items, setItems] = useState<Change[] | null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .listChanges(status)
      .then((result) => {
        if (!cancelled) setItems(result.items);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load changes");
      });
    return () => {
      cancelled = true;
    };
  }, [status, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;

  async function create(e: FormEvent) {
    e.preventDefault();
    try {
      const change = await api.createChange({ title });
      navigate(`/changes/${change.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the change");
    }
  }

  return (
    <>
      <h1>Changes</h1>
      <form className="card row create-row" onSubmit={create}>
        <input className="search" aria-label="New change title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="New change title" required minLength={3} maxLength={200} />
        <button type="submit">Create draft</button>
      </form>
      <label className="list-filter">
        Status
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All</option>
          {Object.entries(CHANGE_STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {error && <p className="error">{error}</p>}
      {items && items.length === 0 && <p className="muted">No changes found.</p>}
      {items && items.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Change</th>
                <th>Type</th>
                <th>Risk</th>
                <th>Status</th>
                <th>Planned start</th>
              </tr>
            </thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link to={`/changes/${c.id}`} className="ticket-title">
                      {c.title}
                    </Link>
                    <div className="ticket-sub">{c.number}</div>
                  </td>
                  <td className="capitalize">{c.change_type}</td>
                  <td>
                    <span className={`badge priority-${c.risk}`}>{c.risk}</span>
                  </td>
                  <td>
                    <span className={`badge state-${c.status}`}>{CHANGE_STATUS_LABELS[c.status]}</span>
                  </td>
                  <td>{c.planned_start ? new Date(c.planned_start).toLocaleString() : "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}