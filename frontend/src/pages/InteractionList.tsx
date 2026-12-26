import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import {
  api,
  CHANNEL_LABELS,
  INTERACTION_STATUS_LABELS,
  type Channel,
  type Interaction,
  type User,
} from "../api";
import { useAuth } from "../auth-context";

function Actions({
  item,
  busy,
  run,
}: {
  item: Interaction;
  busy: boolean;
  run: (action: () => Promise<unknown>) => void;
}) {
  const [number, setNumber] = useState("");
  return (
    <div className="interaction-actions">
      <button disabled={busy} onClick={() => run(() => api.createIncidentFrom(item.id))}>
        Create incident
      </button>
      <button
        className="secondary"
        disabled={busy}
        onClick={() => {
          const note = window.prompt("How was it resolved? (optional)");
          if (note !== null) run(() => api.resolveInteraction(item.id, note));
        }}
      >
        Resolved on first contact
      </button>
      <input
        aria-label={`Ticket number to link to ${item.number}`}
        value={number}
        onChange={(e) => setNumber(e.target.value)}
        placeholder="INC0000012"
        size={12}
      />
      <button
        className="secondary"
        disabled={busy || number.trim() === ""}
        onClick={() => run(() => api.linkInteraction(item.id, number.trim()))}
      >
        Link to ticket
      </button>
    </div>
  );
}

export default function InteractionList() {
  const { isStaff, user } = useAuth();
  const [items, setItems] = useState<Interaction[] | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [status, setStatus] = useState("");
  const [version, setVersion] = useState(0); // bump to reload the list
  const [open, setOpen] = useState(false);
  const [channel, setChannel] = useState<Channel>("phone");
  const [callerId, setCallerId] = useState("");
  const [subject, setSubject] = useState("");
  const [details, setDetails] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isStaff) return;
    api
      .listUsers()
      .then(setUsers)
      .catch(() => setError("Could not load the list of users"));
  }, [isStaff]);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .listInteractions({ status, page_size: 100 })
      .then((result) => {
        if (!cancelled) setItems(result.items);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Could not load interactions");
      });
    return () => {
      cancelled = true;
    };
  }, [status, version, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;

  async function run(action: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await action();
      setVersion((v) => v + 1);
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function create(e: FormEvent) {
    e.preventDefault();
    const ok = await run(() =>
      api.createInteraction({ channel, caller_id: Number(callerId), subject, details }),
    );
    if (!ok) return;
    setCallerId("");
    setSubject("");
    setDetails("");
    setOpen(false);
  }

  return (
    <>
      <div className="row">
        <h1>{user?.role === "admin" ? "Interactions" : "My interactions"}</h1>
        <div className="spacer" />
        <button onClick={() => setOpen((v) => !v)}>{open ? "Cancel" : "Log interaction"}</button>
      </div>

      {open && (
        <form className="card" onSubmit={create}>
          <div className="grid-2">
            <label>
              How did they contact you?
              <select value={channel} onChange={(e) => setChannel(e.target.value as Channel)}>
                {Object.entries(CHANNEL_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Who contacted you?
              <select value={callerId} onChange={(e) => setCallerId(e.target.value)} required>
                <option value="">Choose a user</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.email})
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label>
            Subject
            <input value={subject} onChange={(e) => setSubject(e.target.value)} required minLength={3} maxLength={200} />
          </label>
          <label>
            Details (the caller can see this if you create a ticket)
            <textarea value={details} onChange={(e) => setDetails(e.target.value)} required rows={4} maxLength={10000} />
          </label>
          <button type="submit" disabled={busy}>
            Save interaction
          </button>
        </form>
      )}

      <label className="list-filter">
        Status
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All</option>
          {Object.entries(INTERACTION_STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>

      {error && <p className="error">{error}</p>}
      {items && items.length === 0 && <p className="muted">No interactions found.</p>}
      {items && items.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Interaction</th>
                <th>Channel</th>
                <th>Caller</th>
                <th>Status</th>
                <th>Logged</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id}>
                  <td>
                    <span className="ticket-title">{i.subject}</span>
                    <div className="ticket-sub">{i.number}</div>
                    <details>
                      <summary>Details</summary>
                      <p className="pre">{i.details}</p>
                      {i.resolution_note && <p className="pre">Resolution: {i.resolution_note}</p>}
                    </details>
                    {i.status === "open" && <Actions item={i} busy={busy} run={(a) => void run(a)} />}
                  </td>
                  <td>{CHANNEL_LABELS[i.channel]}</td>
                  <td>{i.caller.name}</td>
                  <td>
                    <span className={`badge state-${i.status}`}>
                      {INTERACTION_STATUS_LABELS[i.status]}
                    </span>
                    {i.ticket && (
                      <div className="ticket-sub">
                        <Link to={`/tickets/${i.ticket.id}`}>{i.ticket.number}</Link>
                      </div>
                    )}
                  </td>
                  <td>
                    {new Date(i.created_at).toLocaleString()}
                    <div className="ticket-sub">by {i.logged_by.name}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
