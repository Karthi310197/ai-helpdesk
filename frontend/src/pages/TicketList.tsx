import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  api,
  PRIORITIES,
  STATUSES,
  TICKET_TYPES,
  type Department,
  type Group,
  type TicketPage,
} from "../api";
import { useAuth } from "../auth-context";
import Badge from "../components/Badge";
import SlaBadge from "../components/SlaBadge";
import { formatDue, formatMinutes } from "../sla";

const PAGE_SIZE = 10;
const TABS = [
  { view: "open", label: "All open" },
  { view: "mine", label: "My tickets" },
  { view: "my_groups", label: "My groups" },
  { view: "unassigned", label: "Unassigned" },
  { view: "at_risk", label: "At risk" },
  { view: "breached", label: "Breached" },
  { view: "", label: "All" },
];

export default function TicketList() {
  const { isStaff, user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [params, setParams] = useSearchParams(); // lets the dashboard open a particular tab
  const onlyMine = params.get("mine") === "1" ? user?.id : undefined;
  const [view, setView] = useState(isStaff ? (params.get("view") ?? "open") : "");
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [ticketType, setTicketType] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [groupId, setGroupId] = useState("");
  const [groups, setGroups] = useState<Group[]>([]);
  const [searchText, setSearchText] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<TicketPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [exporting, setExporting] = useState(false);

  useEffect(() => {
    api.departments().then(setDepartments).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!isStaff) return;
    api.listGroups().then(setGroups).catch(() => undefined);
  }, [isStaff]);

  useEffect(() => {
    if (!isStaff) return;
    Promise.all(
      TABS.map(async (tab) => {
        const result = await api.listTickets({ view: tab.view, page_size: 1 });
        return [tab.view, result.total] as const;
      }),
    )
      .then((entries) => setCounts(Object.fromEntries(entries)))
      .catch(() => undefined);
  }, [isStaff]);

  useEffect(() => {
    let cancelled = false;
    api
      .listTickets({
        view,
        assignee_id: onlyMine,
        status,
        priority,
        ticket_type: ticketType,
        department_id: departmentId,
        group_id: groupId,
        q: query,
        page,
        page_size: PAGE_SIZE,
      })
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
  }, [view, status, priority, ticketType, departmentId, groupId, query, page, onlyMine]);

  function onFilter(setter: (value: string) => void) {
    return (e: ChangeEvent<HTMLSelectElement>) => {
      setter(e.target.value);
      setPage(1);
    };
  }

  function onStatus(e: ChangeEvent<HTMLSelectElement>) {
    const value = e.target.value;
    setStatus(value);
    // The other tabs hide finished tickets, so move to "All" to show them
    if (value === "resolved" || value === "closed") setView("");
    setPage(1);
  }

  function onSearch(e: FormEvent) {
    e.preventDefault();
    setQuery(searchText.trim());
    setPage(1);
  }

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

  const loading = data === null && error === null;
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <div className="row">
        <h1>{isStaff ? "Ticket queue" : "My tickets"}</h1>
        <div className="spacer" />
        {isAdmin && (
          <button className="secondary" disabled={exporting} onClick={() => void exportReport()}>
            {exporting ? "Preparing…" : "Download Excel report"}
          </button>
        )}
        <Link to="/tickets/new" className="button">
          New ticket
        </Link>
      </div>

      {isStaff && (
        <div className="tabs">
          {TABS.map((tab) => (
            <button
              key={tab.label}
              type="button"
              className={view === tab.view ? "active" : ""}
              aria-pressed={view === tab.view}
              onClick={() => {
                setView(tab.view);
                setStatus("");
                setPage(1);
              }}
            >
              {tab.label}
              {counts[tab.view] !== undefined && <span>{counts[tab.view]}</span>}
            </button>
          ))}
        </div>
      )}

      {onlyMine !== undefined && (
        <p className="muted">
          Showing only your tickets.{" "}
          <button type="button" className="link" onClick={() => setParams({})}>
            Show everyone's
          </button>
        </p>
      )}

      <form className="row" onSubmit={onSearch}>
        <input
          className="search"
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
          placeholder="Search by number or title, e.g. INC0000012"
          maxLength={100}
        />
        <button type="submit" className="secondary">
          Search
        </button>
        {query && (
          <button
            type="button"
            className="secondary"
            onClick={() => {
              setSearchText("");
              setQuery("");
              setPage(1);
            }}
          >
            Clear
          </button>
        )}
      </form>

      {isStaff && (
        <div className="filters">
          <label>
            Type
            <select value={ticketType} onChange={onFilter(setTicketType)}>
              <option value="">All</option>
              {TICKET_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.value}
                </option>
              ))}
            </select>
          </label>
          <label>
            Status
            <select value={status} onChange={onStatus}>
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
            <select value={priority} onChange={onFilter(setPriority)}>
              <option value="">All</option>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
          <label>
            Department
            <select value={departmentId} onChange={onFilter(setDepartmentId)}>
              <option value="">All</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Group
            <select value={groupId} onChange={onFilter(setGroupId)}>
              <option value="">All</option>
              {groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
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
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Ticket</th>
                <th>Status</th>
                <th>Priority</th>
                <th>SLA</th>
                {isStaff && <th>Requester</th>}
                <th>Assignee</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((t) => (
                <tr key={t.id}>
                  <td>
                    <Link to={`/tickets/${t.id}`} className="ticket-title">
                      {t.title}
                    </Link>
                    <div className="ticket-sub">
                      {t.number}
                      {t.department && ` · ${t.department.name}`}
                      {isStaff && t.group && ` · ${t.group.name}`}
                    </div>
                  </td>
                  <td>
                    <Badge kind="status" value={t.status} />
                  </td>
                  <td>
                    <Badge kind="priority" value={t.priority} />
                  </td>
                  <td>
                    <SlaBadge sla={t.sla} />
                    {t.sla && t.sla.state !== "none" && (
                      <div className="ticket-sub">
                        {t.sla.remaining_minutes !== null
                          ? `${formatMinutes(t.sla.remaining_minutes)} left`
                          : `Due ${formatDue(t.sla)}`}
                      </div>
                    )}
                  </td>
                  {isStaff && <td>{t.requester.name}</td>}
                  <td>{t.assignee ? t.assignee.name : <span className="muted">Unassigned</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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