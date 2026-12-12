import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  api,
  PRIORITIES,
  STATUSES,
  type TicketDetail,
  type TicketPriority,
  type TicketStatus,
  type TicketUpdate,
  type User,
  type DraftReply,
} from "../api";
import { useAuth } from "../auth-context";
import Badge from "../components/Badge";

const formatDate = (iso: string) => new Date(iso).toLocaleString();

export default function TicketDetailPage() {
  const { id } = useParams();
  const ticketId = Number(id);
  const { isStaff } = useAuth();

  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bump to reload the ticket
  const [staff, setStaff] = useState<User[]>([]);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [draftInfo, setDraftInfo] = useState<DraftReply | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getTicket(ticketId)
      .then((result) => {
        if (cancelled) return;
        setTicket(result);
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setLoadError(err instanceof Error ? err.message : "Failed to load ticket");
      });
    return () => {
      cancelled = true;
    };
  }, [ticketId, version]);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .listUsers()
      .then((users) => {
        if (!cancelled) setStaff(users.filter((u) => u.role !== "user"));
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [isStaff]);

  useEffect(() => {
    if (!ticket || ticket.ai_summary) return;
    const ageMs = Date.now() - new Date(ticket.created_at).getTime();
    if (ageMs > 180_000) return;
    const timer = setTimeout(() => setVersion((v) => v + 1), 3000);
    return () => clearTimeout(timer);
  }, [ticket]);

  async function runAction(action: () => Promise<unknown>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      setVersion((v) => v + 1);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  const update = (changes: TicketUpdate) => runAction(() => api.updateTicket(ticketId, changes));

  async function suggestReply() {
    if (comment.trim() !== "" && !window.confirm("Replace what you typed with an AI draft?")) return;
    setDrafting(true);
    setActionError(null);
    try {
      const draft = await api.draftReply(ticketId);
      setComment(draft.reply);
      setDraftInfo(draft);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not create a draft");
    } finally {
      setDrafting(false);
    }
  }
  function submitComment(e: FormEvent) {
    e.preventDefault();
    const body = comment.trim();
    if (!body) return;
      void runAction(async () => {
      await api.addComment(ticketId, body);
      setComment("");
      setDraftInfo(null);
    });
  }

  if (loadError) {
    return (
      <>
        <p className="error">{loadError}</p>
        <Link to="/">Back to tickets</Link>
      </>
    );
  }
  if (!ticket) return <p className="muted">Loading…</p>;

  return (
    <>
      <p>
        <Link to="/">← Back to tickets</Link>
      </p>

      <div className="card">
        <h1>
          #{ticket.id} {ticket.title}
        </h1>
        <div className="row">
          <Badge kind="status" value={ticket.status} />
          <Badge kind="priority" value={ticket.priority} />
          {ticket.category && <span className="muted">Category: {ticket.category}</span>}
        </div>
        <p className="muted">
          Opened by {ticket.requester.name} on {formatDate(ticket.created_at)}
          {ticket.assignee ? ` · Assigned to ${ticket.assignee.name}` : " · Unassigned"}
        </p>
        <p className="pre">{ticket.description}</p>
      </div>
            {ticket.ai_summary && (
        <div className="card ai-card">
          <h2>AI triage</h2>
          <p className="pre">{ticket.ai_summary}</p>
          {ticket.ai_confidence !== null && (
            <p className="muted">
              Confidence: {Math.round(ticket.ai_confidence * 100)}%
              {ticket.ai_confidence < 0.6 ? " · low, please review" : ""}
            </p>
          )}
        </div>
      )}

      {isStaff && (
        <div className="card">
          <h2>Manage ticket</h2>
          <div className="filters">
            <label>
              Status
              <select
                value={ticket.status}
                disabled={busy}
                onChange={(e) => void update({ status: e.target.value as TicketStatus })}
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Priority
              <select
                value={ticket.priority}
                disabled={busy}
                onChange={(e) => void update({ priority: e.target.value as TicketPriority })}
              >
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Assignee
              <select
                value={ticket.assignee?.id ?? ""}
                disabled={busy}
                onChange={(e) =>
                  void update({
                    assignee_id: e.target.value === "" ? null : Number(e.target.value),
                  })
                }
              >
                <option value="">Unassigned</option>
                {staff.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.role})
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
      )}

      {actionError && <p className="error">{actionError}</p>}

      <div className="card">
        <h2>Comments</h2>
        {ticket.comments.length === 0 && <p className="muted">No comments yet.</p>}
        {ticket.comments.map((c) => (
          <div key={c.id} className="comment">
            <div className="muted">
              <strong>{c.author.name}</strong> ({c.author.role}) · {formatDate(c.created_at)}
            </div>
            <p className="pre">{c.body}</p>
          </div>
        ))}
        <form onSubmit={submitComment}>
                    {isStaff && (
            <div className="row">
              <button
                type="button"
                className="secondary"
                disabled={busy || drafting}
                onClick={() => void suggestReply()}
              >
                {drafting ? "Drafting…" : "Suggest reply"}
              </button>
              {draftInfo && (
                <span className="muted">
                  {draftInfo.source === "ai" ? "AI draft" : "Template draft"}: review and edit before sending
                  {draftInfo.articles.length > 0 &&
                    ` · based on: ${draftInfo.articles.map((a) => a.title).join(", ")}`}
                </span>
              )}
            </div>
          )}
          {draftInfo && draftInfo.warnings.length > 0 && (
            <p className="error">Check before sending: {draftInfo.warnings.join(" ")}</p>
          )}
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            rows={3}
            maxLength={5000}
            placeholder="Write a comment…"
          />
          <button type="submit" disabled={busy || comment.trim() === ""}>
            Add comment
          </button>
        </form>
      </div>

      <div className="card">
        <h2>History</h2>
        <ul className="history">
          {ticket.status_history.map((h, index) => (
            <li key={index} className="muted">
              {h.from_status ? `${h.from_status} → ${h.to_status}` : `Created as ${h.to_status}`} ·{" "}
              {formatDate(h.created_at)}
            </li>
          ))}
        </ul>
      </div>
    </>
  );
}
