import { useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import {
  api,
  PRIORITIES,
  RESOLUTIONS,
  STATUSES,
  resolutionLabel,
  type CategoryNode,
  type Department,
  type DraftReply,
  type Group,
  type ResolutionCode,
  type TicketDetail,
  type TicketPriority,
  type TicketStatus,
  type TicketUpdate,
  type User,
} from "../api";
import { useAuth } from "../auth-context";
import Badge from "../components/Badge";
import EscalatePanel from "../components/EscalatePanel";
import ResolveByMe from "../components/ResolveByMe";
import SlaBadge from "../components/SlaBadge";
import { formatDue, formatMinutes } from "../sla";
import AttachmentGallery from "../components/AttachmentGallery";
import TicketProblemPanel from "../components/TicketProblemPanel";
import TicketInteractions from "../components/TicketInteractions";
import SimilarTickets from "../components/SimilarTickets";
const formatDate = (iso: string) => new Date(iso).toLocaleString();

export default function TicketDetailPage() {
  const { id } = useParams();
  const ticketId = Number(id);
  const { isStaff, user } = useAuth();
  const location = useLocation();
  const notice = (location.state as { notice?: string } | null)?.notice ?? null;

  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bump to reload the ticket
  const [staff, setStaff] = useState<User[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [tree, setTree] = useState<CategoryNode[]>([]);
  const [comment, setComment] = useState("");
  const [internal, setInternal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [draftInfo, setDraftInfo] = useState<DraftReply | null>(null);
  const [resolveTarget, setResolveTarget] = useState<TicketStatus | null>(null);
  const [resolutionCode, setResolutionCode] = useState<ResolutionCode>("solution_provided");
  const [resolutionNote, setResolutionNote] = useState("");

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
    let cancelled = false;
    api
      .categories()
      .then((result) => {
        if (!cancelled) setTree(result);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .listUsers()
      .then((users) => {
        if (!cancelled) setStaff(users.filter((u) => u.role !== "user"));
      })
      .catch(() => undefined);
    api
      .listGroups()
      .then((result) => {
        if (!cancelled) setGroups(result);
      })
      .catch(() => undefined);
    api
      .departments()
      .then((result) => {
        if (!cancelled) setDepartments(result);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [isStaff]);

  // Triage finishes a little after creation, so refresh for the first three minutes
  useEffect(() => {
    if (!ticket || ticket.ai_summary) return;
    const ageMs = Date.now() - new Date(ticket.created_at).getTime();
    if (ageMs > 180_000) return;
    const timer = setTimeout(() => setVersion((v) => v + 1), 3000);
    return () => clearTimeout(timer);
  }, [ticket]);

  async function runAction(action: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      setVersion((v) => v + 1);
      return true;
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Something went wrong");
      return false;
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
      setInternal(false); // a draft is meant for the requester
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
      await api.addComment(ticketId, body, internal);
      setComment("");
      setInternal(false);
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

  const isClosed = ticket.status === "resolved" || ticket.status === "closed";
  const isRequester = user !== null && ticket.requester.id === user.id;
  const currentCategory = tree.find((c) => c.slug === ticket.category);
  const subcategoryOptions = currentCategory?.children ?? [];
  const categoryName = currentCategory?.name ?? ticket.category;
  const subcategoryName =
    subcategoryOptions.find((s) => s.slug === ticket.subcategory)?.name ?? ticket.subcategory;

  function changeStatus(next: TicketStatus) {
    // Resolving or closing needs a resolution first
    if ((next === "resolved" || next === "closed") && !ticket?.resolution_code) {
      setResolveTarget(next);
      return;
    }
    void update({ status: next });
  }

  async function confirmResolution() {
    if (!resolveTarget) return;
    const ok = await update({
      status: resolveTarget,
      resolution_code: resolutionCode,
      resolution_note: resolutionNote.trim() || null,
    });
    if (ok) {
      setResolveTarget(null);
      setResolutionNote("");
    }
  }

  // Comments and status changes in one list, oldest first
  const timeline = [
    ...ticket.comments.map((c) => ({ at: c.created_at, comment: c, change: null })),
    ...ticket.status_history.map((h) => ({ at: h.created_at, comment: null, change: h })),
  ].sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());

  const sla = ticket.sla && ticket.sla.state !== "none" ? ticket.sla : null;
  const slaUsed =
    sla && sla.remaining_minutes !== null && sla.target_minutes
      ? Math.min(100, Math.max(0, 100 - (sla.remaining_minutes / sla.target_minutes) * 100))
      : null;

  return (
    <>
      <p>
        <Link to="/">← Back to tickets</Link>
      </p>

      <header className="ticket-header">
        <h1>{ticket.title}</h1>
        <div className="row">
          <span className={`badge type-${ticket.ticket_type}`}>{ticket.ticket_type}</span>
          <Badge kind="status" value={ticket.status} />
          <Badge kind="priority" value={ticket.priority} />
          {ticket.escalation_level > 0 && (
            <span className="badge escalated">Escalated L{ticket.escalation_level}</span>
          )}
          <span className="muted">
            {ticket.number} · Opened by {ticket.requester.name} on {formatDate(ticket.created_at)}
          </span>
        </div>
      </header>
      {notice && <p className="error">{notice}</p>}

      <div className="ticket-layout">
        <div className="ticket-main">
          <div className="card">
            <h2>Description</h2>
            <p className="pre">{ticket.description}</p>
            {!isStaff && (
              <p className="muted">
                {categoryName
                  ? `Category: ${categoryName}${subcategoryName ? ` › ${subcategoryName}` : ""}`
                  : "Category: not set"}
                {ticket.department ? ` · Department: ${ticket.department.name}` : ""}
                {ticket.assignee ? ` · Assigned to ${ticket.assignee.name}` : " · Unassigned"}
              </p>
            )}
          </div>
      {ticket.resolution_code && (
        <div className="card resolution-card">
          <h2>Resolution</h2>
          <p>
            <strong>{resolutionLabel(ticket.resolution_code)}</strong>
            {ticket.resolved_at ? ` · ${formatDate(ticket.resolved_at)}` : ""}
          </p>
          {ticket.resolution_note && <p className="pre">{ticket.resolution_note}</p>}
          {isStaff && (
            <Link
              to="/knowledge/new"
              className="button"
              state={{
                title: ticket.title,
                category: ticket.category ?? "",
                symptoms: ticket.description.slice(0, 3000),
                steps: ticket.resolution_note ?? "",
                tags: [],
                source_ticket_id: ticket.id,
              }}
            >
              Create article
            </Link>
          )}
        </div>
      )}

      <AttachmentGallery
        ticketId={ticketId}
        attachments={ticket.attachments}
        canUpload={isStaff || (isRequester && ticket.status !== "closed")}
        currentUserId={user?.id ?? null}
        isStaff={isStaff}
        onChanged={() => setVersion((v) => v + 1)}
      />
          <div className="card">
            <h2>Conversation</h2>
            {timeline.map((item, index) =>
              item.comment ? (
                <div
                  key={`c${item.comment.id}`}
                  className={item.comment.is_internal ? "message internal" : "message"}
                >
                  <div className="muted">
                    <strong>{item.comment.author.name}</strong> ({item.comment.author.role}) ·{" "}
                    {formatDate(item.comment.created_at)}
                    {item.comment.is_internal && (
                      <span className="badge internal-note">internal note</span>
                    )}
                  </div>
                  <p className="pre">{item.comment.body}</p>
                </div>
              ) : (
                <p key={`h${index}`} className="event">
                  {item.change.from_status
                    ? `Status changed from ${item.change.from_status} to ${item.change.to_status}`
                    : "Ticket created"}{" "}
                  · {formatDate(item.at)}
                </p>
              ),
            )}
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
                  {draftInfo.source === "ai" ? "AI draft" : "Template draft"}: review and edit before
                  sending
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
            placeholder={internal ? "Write an internal note…" : "Write a comment…"}
          />
          <div className="composer-actions">
          {isStaff && (
            <label className="checkbox">
              <input
                type="checkbox"
                checked={internal}
                onChange={(e) => setInternal(e.target.checked)}
              />
              Internal note (hidden from the requester, no email)
            </label>
          )}
          <span className="spacer" />
          <button type="submit" disabled={busy || comment.trim() === ""}>
            {internal ? "Add internal note" : "Add comment"}
          </button>
          </div>
        </form>
          </div>
        </div>

        <aside className="ticket-side" aria-label="Ticket details">
          {sla && (
            <div className={`card sla-card ${sla.state}`}>
              <h2>
                SLA <SlaBadge sla={sla} />
              </h2>
              {sla.remaining_minutes !== null ? (
                <p className="countdown">
                  {formatMinutes(sla.remaining_minutes)} <small>left</small>
                </p>
              ) : (
                sla.state === "paused" && <p>The clock is paused while the ticket is pending.</p>
              )}
              {slaUsed !== null && (
                <div className="sla-track" aria-hidden="true">
                  <div style={{ width: `${slaUsed}%` }} />
                </div>
              )}
              <p className="muted">Due {formatDue(sla)}</p>
              {sla.target_minutes !== null && (
                <p className="muted">
                  Target: {formatMinutes(sla.target_minutes)} of business time (
                  {sla.business_timezone})
                </p>
              )}
            </div>
          )}
          {isRequester && !isClosed && (
            <ResolveByMe ticketId={ticketId} onDone={() => setVersion((v) => v + 1)} />
          )}
      {isStaff && resolveTarget && (
        <div className="card">
          <h2>Resolution</h2>
          <p className="muted">Say how this ticket was resolved before setting it to {resolveTarget}.</p>
          <label>
            Resolution
            <select
              value={resolutionCode}
              onChange={(e) => setResolutionCode(e.target.value as ResolutionCode)}
            >
              {RESOLUTIONS.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Note (optional)
            <textarea
              value={resolutionNote}
              onChange={(e) => setResolutionNote(e.target.value)}
              rows={3}
              maxLength={2000}
              placeholder="What was done?"
            />
          </label>
          <div className="row">
            <button disabled={busy} onClick={() => void confirmResolution()}>
              Set to {resolveTarget}
            </button>
            <button className="secondary" disabled={busy} onClick={() => setResolveTarget(null)}>
              Cancel
            </button>
          </div>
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
                onChange={(e) => changeStatus(e.target.value as TicketStatus)}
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
              Assignment group
              <select
                value={ticket.group?.id ?? ""}
                disabled={busy}
                onChange={(e) =>
                  void update({ group_id: e.target.value === "" ? null : Number(e.target.value) })
                }
              >
                <option value="">No group</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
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
                {/* A disabled account can still be named on an old ticket */}
                {ticket.assignee && !staff.some((u) => u.id === ticket.assignee?.id) && (
                  <option value={ticket.assignee.id}>{ticket.assignee.name}</option>
                )}
                {staff.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.role})
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!isClosed && !resolveTarget && (
            <button className="wide" disabled={busy} onClick={() => changeStatus("resolved")}>
              Resolve ticket…
            </button>
          )}
        </div>
      )}
      {isStaff && (
        <div className="card">
          <h2>Classification</h2>
          <div className="filters">
            <label>
              Department
              <select
                value={ticket.department?.id ?? ""}
                disabled={busy}
                onChange={(e) =>
                  void update({
                    department_id: e.target.value === "" ? null : Number(e.target.value),
                  })
                }
              >
                <option value="">Not specified</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Category
              <select
                value={ticket.category ?? ""}
                disabled={busy}
                onChange={(e) => void update({ category: e.target.value || null, subcategory: null })}
              >
                <option value="">Not set</option>
                {ticket.category && !currentCategory && (
                  <option value={ticket.category}>{ticket.category}</option>
                )}
                {tree.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Subcategory
              <select
                value={ticket.subcategory ?? ""}
                disabled={busy || !ticket.category}
                onChange={(e) => void update({ subcategory: e.target.value || null })}
              >
                <option value="">Not set</option>
                {subcategoryOptions.map((s) => (
                  <option key={s.slug} value={s.slug}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
      )}
      {isStaff && (
        <EscalatePanel
          ticketId={ticketId}
          level={ticket.escalation_level}
          closed={isClosed}
          onDone={() => setVersion((v) => v + 1)}
        />
      )}
      {isStaff && ticket.ticket_type === "incident" && (
        <TicketProblemPanel ticketId={ticketId} number={ticket.number} title={ticket.title} />
      )}
      {isStaff && <TicketInteractions ticketId={ticketId} />}
      {isStaff && <SimilarTickets key={ticketId} ticketId={ticketId} />}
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

      <div className="card">
        <h2>Contact details</h2>
        <dl className="details grid-2">
          <div>
            <dt>Name</dt>
            <dd>{ticket.contact_name ?? ticket.requester.name}</dd>
          </div>
          <div>
            <dt>Email</dt>
            <dd>{ticket.contact_email ?? ticket.requester.email}</dd>
          </div>
          <div>
            <dt>Phone</dt>
            <dd>{ticket.contact_phone ?? "Not provided"}</dd>
          </div>
          <div>
            <dt>Available time to contact</dt>
            <dd>{ticket.contact_hours ?? "Not provided"}</dd>
          </div>
        </dl>
      </div>

        </aside>
      </div>

      {actionError && (
        <p className="toast" role="alert">
          {actionError}
        </p>
      )}
    </>
  );
}
