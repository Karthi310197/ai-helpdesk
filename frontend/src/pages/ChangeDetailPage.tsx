import { useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { api, CHANGE_STATUS_LABELS, type ChangeDetail, type ChangeInput, type User } from "../api";
import { useAuth } from "../auth-context";

function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

// The normal path of a change. Rejected and cancelled changes leave it.
const STEPS = ["draft", "submitted", "approved", "scheduled", "implementing", "implemented", "closed"];

const toIso = (value: string) => (value ? new Date(value).toISOString() : null);

const PLANS = [
  ["reason", "Reason"],
  ["implementation_plan", "Implementation plan"],
  ["test_plan", "Test plan"],
  ["rollback_plan", "Rollback plan"],
] as const;

function ChangeForm({
  change,
  staff,
  run,
}: {
  change: ChangeDetail;
  staff: User[];
  run: (action: () => Promise<ChangeDetail>) => void;
}) {
  const [type, setType] = useState(change.change_type);
  const [risk, setRisk] = useState(change.risk);
  const [plans, setPlans] = useState({
    reason: change.reason ?? "",
    implementation_plan: change.implementation_plan ?? "",
    test_plan: change.test_plan ?? "",
    rollback_plan: change.rollback_plan ?? "",
  });
  const [start, setStart] = useState(toLocalInput(change.planned_start));
  const [end, setEnd] = useState(toLocalInput(change.planned_end));
  const [problem, setProblem] = useState(change.problem?.number ?? "");
  const [note, setNote] = useState("");
  const draft = change.status === "draft";
  const finished = change.status === "closed" || change.status === "cancelled";

  const input = (): ChangeInput => ({
    change_type: type,
    risk,
    ...plans,
    planned_start: toIso(start),
    planned_end: toIso(end),
    problem_number: problem,
  });

  function move(to: string) {
    run(async () => {
      // Submitting saves the form first, so nothing typed is lost
      if (draft && to === "submitted") await api.updateChange(change.id, input());
      return api.moveChange(change.id, to, note);
    });
  }

  return (
    <>
      <div className="card">
        <h2>Plan</h2>
        <div className="filters">
          <label>
            Type
            <select value={type} disabled={!draft} onChange={(e) => setType(e.target.value)}>
              <option value="standard">standard</option>
              <option value="normal">normal</option>
              <option value="emergency">emergency</option>
            </select>
          </label>
          <label>
            Risk
            <select value={risk} disabled={!draft} onChange={(e) => setRisk(e.target.value)}>
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
            </select>
          </label>
          <label>
            Planned start
            <input type="datetime-local" value={start} disabled={!draft} onChange={(e) => setStart(e.target.value)} />
          </label>
          <label>
            Planned end
            <input type="datetime-local" value={end} disabled={!draft} onChange={(e) => setEnd(e.target.value)} />
          </label>
          <label>
            Problem number
            <input value={problem} disabled={!draft} onChange={(e) => setProblem(e.target.value)} placeholder="PRB0000001" />
          </label>
          <label>
            Assignee
            <select
              value={change.assignee?.id ?? ""}
              disabled={finished}
              onChange={(e) =>
                run(() => api.updateChange(change.id, { assignee_id: e.target.value ? Number(e.target.value) : null }))
              }
            >
              <option value="">Unassigned</option>
              {staff.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {PLANS.map(([field, label]) => (
          <label key={field}>
            {label}
            <textarea
              rows={3}
              maxLength={5000}
              value={plans[field]}
              disabled={!draft}
              onChange={(e) => setPlans((p) => ({ ...p, [field]: e.target.value }))}
            />
          </label>
        ))}
        {draft && <button onClick={() => run(() => api.updateChange(change.id, input()))}>Save draft</button>}
      </div>

      {change.allowed_transitions.length > 0 && (
        <div className="card">
          <h2>Next step</h2>
          <label>
            Note (required to reject, cancel or close)
            <textarea rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="row">
            {change.allowed_transitions.map((to) => (
              <button key={to} className="secondary" onClick={() => move(to)}>
                Move to {CHANGE_STATUS_LABELS[to]}
              </button>
            ))}
          </div>
        </div>
      )}
    </>
  );
}

export default function ChangeDetailPage() {
  const changeId = Number(useParams().id);
  const { isStaff } = useAuth();
  const [change, setChange] = useState<ChangeDetail | null>(null);
  const [staff, setStaff] = useState<User[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    Promise.all([api.getChange(changeId), api.listUsers()])
      .then(([result, users]) => {
        if (cancelled) return;
        setChange(result);
        setStaff(users.filter((u) => u.role !== "user"));
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load the change");
      });
    return () => {
      cancelled = true;
    };
  }, [changeId, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;
  if (!change) return <p className={error ? "error" : "muted"}>{error ?? "Loading…"}</p>;

  async function run(action: () => Promise<ChangeDetail>) {
    setError(null);
    try {
      setChange(await action());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    }
  }

  return (
    <>
      <p>
        <Link to="/changes">← Back to changes</Link>
      </p>
      <header className="ticket-header">
        <h1>{change.title}</h1>
        <div className="row">
          <span className={`badge state-${change.status}`}>{CHANGE_STATUS_LABELS[change.status]}</span>
          {change.change_type === "emergency" && (
            <span className="badge priority-urgent">emergency</span>
          )}
          <span className="muted">{change.number}</span>
        </div>
      </header>
      {STEPS.includes(change.status) && (
        <ol className="stepper">
          {STEPS.map((step, index) => (
            <li
              key={step}
              className={
                step === change.status ? "current" : index < STEPS.indexOf(change.status) ? "done" : ""
              }
              aria-current={step === change.status ? "step" : undefined}
            >
              {CHANGE_STATUS_LABELS[step]}
            </li>
          ))}
        </ol>
      )}
      {change.overlaps.length > 0 && <p className="error">Overlaps with {change.overlaps.join(", ")}</p>}
      {error && <p className="error">{error}</p>}
      <div className="ticket-layout">
        <div>
      <ChangeForm key={change.updated_at} change={change} staff={staff} run={(action) => void run(action)} />
        </div>
        <aside aria-label="Change details">
      <div className="card">
        <h2>Details</h2>
        <p className="muted">
          Created by {change.created_by.name}
          {change.approved_by ? ` · Approved by ${change.approved_by.name}` : ""}
        </p>
        {change.problem && (
          <p>
            Fixes <Link to={`/problems/${change.problem.id}`}>{change.problem.number}</Link> {change.problem.title}
          </p>
        )}
      </div>
      <div className="card">
        <h2>History</h2>
        <ul className="history">
          {change.history.map((h, index) => (
            <li key={index} className="muted">
              {CHANGE_STATUS_LABELS[h.to_status]} by {h.changed_by.name}, {new Date(h.created_at).toLocaleString()}
              {h.note ? `: ${h.note}` : ""}
            </li>
          ))}
        </ul>
      </div>
        </aside>
      </div>
    </>
  );
}