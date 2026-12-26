import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import {
  api,
  PRIORITIES,
  PROBLEM_STATUS_LABELS,
  type ProblemChanges,
  type ProblemDetail,
  type TicketPriority,
  type User,
} from "../api";
import { useAuth } from "../auth-context";
import Badge from "../components/Badge";

function ProblemForm({
  problem,
  staff,
  onSave,
}: {
  problem: ProblemDetail;
  staff: User[];
  onSave: (changes: ProblemChanges) => void;
}) {
  const [rootCause, setRootCause] = useState(problem.root_cause ?? "");
  const [workaround, setWorkaround] = useState(problem.workaround ?? "");
  const [priority, setPriority] = useState<TicketPriority>(problem.priority);
  const [assignee, setAssignee] = useState(problem.assignee ? String(problem.assignee.id) : "");
  const closed = problem.status === "closed";

  const changes = (status?: string): ProblemChanges => ({
    root_cause: rootCause,
    workaround,
    priority,
    assignee_id: assignee ? Number(assignee) : null,
    status,
  });

  return (
    <div className="card">
      <h2>Investigation</h2>
      <label>
        Root cause
        <textarea value={rootCause} disabled={closed} rows={4} maxLength={5000} onChange={(e) => setRootCause(e.target.value)} />
      </label>
      <label>
        Workaround
        <textarea value={workaround} disabled={closed} rows={3} maxLength={5000} onChange={(e) => setWorkaround(e.target.value)} />
      </label>
      <div className="filters">
        <label>
          Priority
          <select value={priority} disabled={closed} onChange={(e) => setPriority(e.target.value as TicketPriority)}>
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>
        <label>
          Assignee
          <select value={assignee} disabled={closed} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">Unassigned</option>
            {staff.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!closed && (
        <div className="row">
          <button onClick={() => onSave(changes())}>Save</button>
          {problem.allowed_transitions.map((next) => (
            <button key={next} className="secondary" onClick={() => onSave(changes(next))}>
              Move to {PROBLEM_STATUS_LABELS[next]}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ProblemDetailPage() {
  const problemId = Number(useParams().id);
  const { isStaff } = useAuth();
  const [problem, setProblem] = useState<ProblemDetail | null>(null);
  const [staff, setStaff] = useState<User[]>([]);
  const [number, setNumber] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    Promise.all([api.getProblem(problemId), api.listUsers()])
      .then(([result, users]) => {
        if (cancelled) return;
        setProblem(result);
        setStaff(users.filter((u) => u.role !== "user"));
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load the problem");
      });
    return () => {
      cancelled = true;
    };
  }, [problemId, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;
  if (!problem) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;

  async function run(action: () => Promise<ProblemDetail>) {
    setError(null);
    try {
      setProblem(await action());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  function link(e: FormEvent) {
    e.preventDefault();
    void run(async () => {
      const result = await api.linkIncident(problemId, number.trim());
      setNumber("");
      return result;
    });
  }

  const closed = problem.status === "closed";
  return (
    <>
      <p>
        <Link to="/problems">← Back to problems</Link>
      </p>
      <header className="ticket-header">
        <h1>{problem.title}</h1>
        <div className="row">
          <span className={`badge state-${problem.status}`}>
            {PROBLEM_STATUS_LABELS[problem.status]}
          </span>
          <Badge kind="priority" value={problem.priority} />
          <span className="muted">{problem.number}</span>
        </div>
      </header>
      {error && <p className="error">{error}</p>}
      <div className="ticket-layout">
        <div>
      <div className="card">
        <h2>Description</h2>
        <p className="pre">{problem.description}</p>
      </div>
      <ProblemForm
        key={problem.updated_at}
        problem={problem}
        staff={staff}
        onSave={(changes) => void run(() => api.updateProblem(problemId, changes))}
      />
        </div>
        <aside aria-label="Linked incidents">
      <div className="card">
        <h2>Linked incidents</h2>
        {problem.incidents.length === 0 && <p className="muted">None yet.</p>}
        <ul className="history">
          {problem.incidents.map((i) => (
            <li key={i.id}>
              <Link to={`/tickets/${i.id}`}>{i.number}</Link> {i.title} <span className="muted">({i.status})</span>{" "}
              {!closed && (
                <button className="secondary" onClick={() => void run(() => api.unlinkIncident(problemId, i.id))}>
                  Remove
                </button>
              )}
            </li>
          ))}
        </ul>
        {!closed && (
          <form className="row" onSubmit={link}>
            <input className="search" value={number} onChange={(e) => setNumber(e.target.value)} placeholder="Incident number, e.g. INC0000012" required />
            <button type="submit">Link incident</button>
          </form>
        )}
      </div>
        </aside>
      </div>
    </>
  );
}