import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, PRIORITIES, STATUSES, type TicketPage } from "../api";
import { useAuth } from "../auth-context";
import Badge from "../components/Badge";

const PAGE_SIZE = 10;

export default function TicketList() {
  const { isStaff } = useAuth();
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<TicketPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  async function exportReport() {
    setExporting(true);
    try {
      await api.downloadReport();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not download the report");
    } finally {
      setExporting(false);
    }
  }
  useEffect(() => {
    let cancelled = false;
    api
      .listTickets({ status, priority, page, page_size: PAGE_SIZE })
      .then((result) => {
        if (cancelled) return;
        setData(result);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load tickets");
      });
    return () => {
      cancelled = true;
    };
  }, [status, priority, page]);

  const loading = data === null && error === null;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <div className="row">
        <h1>{isStaff ? "Ticket queue" : "My tickets"}</h1>
        <div className="spacer" />
                {isStaff && (
          <button className="secondary" disabled={exporting} onClick={() => void exportReport()}>
            {exporting ? "Preparing…" : "Download Excel report"}
          </button>
        )}
        <Link to="/tickets/new" className="button">
          New ticket
        </Link>
      </div>

      {isStaff && (
        <div className="filters">
          <label>
            Status
            <select
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All</option>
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
              value={priority}
              onChange={(e) => {
                setPriority(e.target.value);
                setPage(1);
              }}
            >
              <option value="">All</option>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      {error && <p className="error">{error}</p>}
      {loading && <p className="muted">Loading…</p>}
      {data && data.items.length === 0 && <p className="muted">No tickets found.</p>}

      {data && data.items.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Title</th>
              <th>Status</th>
              <th>Priority</th>
              {isStaff && <th>Requester</th>}
              <th>Assignee</th>
              <th>Created</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((t) => (
              <tr key={t.id}>
                <td>{t.id}</td>
                <td>
                  <Link to={`/tickets/${t.id}`}>{t.title}</Link>
                </td>
                <td>
                  <Badge kind="status" value={t.status} />
                </td>
                <td>
                  <Badge kind="priority" value={t.priority} />
                </td>
                {isStaff && <td>{t.requester.name}</td>}
                <td>{t.assignee ? t.assignee.name : <span className="muted">Unassigned</span>}</td>
                <td>{new Date(t.created_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {data && data.total > 0 && (
        <div className="row pager">
          <button className="secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            Previous
          </button>
          <span className="muted">
            Page {page} of {totalPages} · {data.total} tickets
          </span>
          <button
            className="secondary"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </button>
        </div>
      )}
    </>
  );
}
