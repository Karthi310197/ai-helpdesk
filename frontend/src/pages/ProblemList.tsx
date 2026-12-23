import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, PROBLEM_STATUS_LABELS, type Problem } from "../api";
import { useAuth } from "../auth-context";

export default function ProblemList() {
  const { isStaff } = useAuth();
  const navigate = useNavigate();
  const prefill = (useLocation().state ?? {}) as { incident?: string; title?: string };
  const [status, setStatus] = useState("");
  const [problems, setProblems] = useState<Problem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(Boolean(prefill.incident));
  const [title, setTitle] = useState(prefill.title ?? "");
  const [description, setDescription] = useState("");

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .listProblems({ status, page_size: 100 })
      .then((result) => {
        if (!cancelled) setProblems(result.items);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load problems");
      });
    return () => {
      cancelled = true;
    };
  }, [status, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;

  async function create(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const problem = await api.createProblem({
        title,
        description,
        incident_number: prefill.incident,
      });
      navigate(`/problems/${problem.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the problem");
    }
  }

  return (
    <>
      <div className="row">
        <h1>Problems</h1>
        <div className="spacer" />
        <button onClick={() => setOpen((v) => !v)}>{open ? "Cancel" : "New problem"}</button>
      </div>

      {open && (
        <form className="card" onSubmit={create}>
          {prefill.incident && <p className="muted">Will be linked to {prefill.incident}</p>}
          <label>
            Title
            <input value={title} onChange={(e) => setTitle(e.target.value)} required minLength={3} maxLength={200} />
          </label>
          <label>
            Description
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} required rows={5} />
          </label>
          <button type="submit">Create problem</button>
        </form>
      )}

      <label>
        Status
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All</option>
          {Object.entries(PROBLEM_STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>

      {error && <p className="error">{error}</p>}
      {problems && problems.length === 0 && <p className="muted">No problems found.</p>}
      {problems && problems.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Number</th>
              <th>Title</th>
              <th>Status</th>
              <th>Priority</th>
              <th>Incidents</th>
            </tr>
          </thead>
          <tbody>
            {problems.map((p) => (
              <tr key={p.id}>
                <td>
                  <Link to={`/problems/${p.id}`}>{p.number}</Link>
                </td>
                <td>{p.title}</td>
                <td>{PROBLEM_STATUS_LABELS[p.status] ?? p.status}</td>
                <td>{p.priority}</td>
                <td>{p.incident_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}