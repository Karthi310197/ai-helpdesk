import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { api, type AnalyticsSummary, type DailyPoint, type KnowledgeGaps } from "../api";
import { useAuth } from "../auth-context";

const pct = (value: number | null): string =>
  value === null ? "–" : `${Math.round(value * 100)}%`;

function hours(value: number | null): string {
  if (value === null) return "–";
  return value < 1 ? `${Math.round(value * 60)} min` : `${value.toFixed(1)} h`;
}

function Stat({
  label,
  value,
  hint,
  to,
  tone,
}: {
  label: string;
  value: string | number;
  hint?: string;
  to?: string;
  tone?: "bad" | "warn";
}) {
  const body = (
    <>
      <div className="label">
        {tone && <span aria-hidden="true">{tone === "bad" ? "● " : "▲ "}</span>}
        {label}
      </div>
      <div className="value">{value}</div>
      {hint && <div className="hint">{hint}</div>}
    </>
  );
  const className = tone ? `stat ${tone}` : "stat";
  return to ? (
    <Link to={to} className={`${className} stat-link`}>
      {body}
    </Link>
  ) : (
    <div className={className}>{body}</div>
  );
}

function BarList({ title, data }: { title: string; data: Record<string, number> }) {
  const entries = Object.entries(data);
  const max = Math.max(1, ...entries.map(([, value]) => value));
  return (
    <div className="card">
      <h2>{title}</h2>
      {entries.length === 0 && <p className="muted">No data yet.</p>}
      {entries.map(([name, value]) => (
        <div className="bar-row" key={name} title={`${name}: ${value}`}>
          <span className="bar-name">{name}</span>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${(value / max) * 100}%` }} />
          </div>
          <span>{value}</span>
        </div>
      ))}
    </div>
  );
}

// A column with rounded top corners that sits flat on the baseline
function column(x: number, base: number, width: number, height: number): string {
  if (height <= 0) return "";
  const r = Math.min(4, width / 2, height);
  const top = base - height;
  return `M${x},${base}V${top + r}Q${x},${top} ${x + r},${top}H${x + width - r}Q${x + width},${top} ${x + width},${top + r}V${base}Z`;
}

const shortDate = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });

function DailyChart({ points }: { points: DailyPoint[] }) {
  const [active, setActive] = useState<number | null>(null);
  const width = 1000;
  const height = 220;
  const left = 32;
  const top = 10;
  const base = height - 24;
  const step = Math.max(1, Math.ceil(Math.max(0, ...points.flatMap((p) => [p.created, p.resolved])) / 4));
  const max = step * 4;
  const slot = (width - left) / Math.max(points.length, 1);
  const bar = Math.min(Math.max((slot - 4) / 2, 1.5), 18);
  const scale = (value: number) => (value / max) * (base - top);
  const point = active === null ? null : points[active];
  return (
    <>
      <div className="chart-head">
        <span className="legend">
          <span><i className="swatch created" /> Created</span>
          <span><i className="swatch resolved" /> Resolved</span>
        </span>
        <span className="muted">
          {point
            ? `${shortDate(point.date)}: ${point.created} created, ${point.resolved} resolved`
            : "Hover over a day for details"}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label="Tickets created and resolved per day"
        className="daily-chart"
        onMouseLeave={() => setActive(null)}
      >
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line x1={left} x2={width} y1={base - scale(i * step)} y2={base - scale(i * step)} className="gridline" />
            <text x={left - 8} y={base - scale(i * step) + 4} textAnchor="end">
              {i * step}
            </text>
          </g>
        ))}
        {points.map((p, i) => {
          const x = left + i * slot + (slot - bar * 2 - 2) / 2;
          return (
            <g key={p.date} onMouseEnter={() => setActive(i)}>
              <rect x={left + i * slot} y={top} width={slot} height={base - top} className={active === i ? "slot active" : "slot"} />
              <path d={column(x, base, bar, scale(p.created))} className="bar-created" />
              <path d={column(x + bar + 2, base, bar, scale(p.resolved))} className="bar-resolved" />
            </g>
          );
        })}
        {points.length > 0 && (
          <>
            <text x={left} y={height - 6}>{shortDate(points[0].date)}</text>
            <text x={width} y={height - 6} textAnchor="end">
              {shortDate(points[points.length - 1].date)}
            </text>
          </>
        )}
      </svg>
      <details className="chart-table">
        <summary>Show as table</summary>
        <table>
          <thead>
            <tr>
              <th>Date (UTC)</th>
              <th>Created</th>
              <th>Resolved</th>
            </tr>
          </thead>
          <tbody>
            {points
              .filter((p) => p.created > 0 || p.resolved > 0)
              .map((p) => (
                <tr key={p.date}>
                  <td>{shortDate(p.date)}</td>
                  <td>{p.created}</td>
                  <td>{p.resolved}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </details>
    </>
  );
}

export default function Dashboard() {
  const { isStaff, user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [days, setDays] = useState(30);
  const [data, setData] = useState<AnalyticsSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [gaps, setGaps] = useState<KnowledgeGaps | null>(null);
  const [gapsBusy, setGapsBusy] = useState(false);
  const [gapsError, setGapsError] = useState<string | null>(null);

  useEffect(() => {
    if (!isStaff) return;
    let cancelled = false;
    api
      .analyticsSummary(days)
      .then((result) => {
        if (cancelled) return;
        setData(result);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load the dashboard");
      });
    return () => {
      cancelled = true;
    };
  }, [days, isStaff]);

  if (!isStaff) return <Navigate to="/" replace />;

  async function findGaps() {
    setGapsBusy(true);
    setGapsError(null);
    try {
      setGaps(await api.knowledgeGaps(days));
    } catch (err) {
      setGapsError(err instanceof Error ? err.message : "Could not run the check");
    } finally {
      setGapsBusy(false);
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;

  const ss = data.self_service;
  // An agent's cards open the queue filtered to their own tickets
  const queue = (view: string) => `/?view=${view}${data.scope === "mine" ? "&mine=1" : ""}`;
  return (
    <>
      <div className="row">
        <h1>{data.scope === "mine" ? "My dashboard" : "Dashboard"}</h1>
        <div className="spacer" />
        <label>
          Period
          <select
            value={days}
            onChange={(e) => {
              setDays(Number(e.target.value));
              setGaps(null);
            }}
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        </label>
      </div>

      <h2 className="section-title">Right now</h2>
      <div className="stat-grid">
        <Stat label="Open tickets" value={data.totals.open_now} hint="View queue →" to={queue("open")} />
        <Stat
          label="Breached"
          value={data.sla.open.breached}
          hint="View tickets →"
          to={queue("breached")}
          tone={data.sla.open.breached > 0 ? "bad" : undefined}
        />
        <Stat
          label="At risk"
          value={data.sla.open.at_risk}
          hint="View tickets →"
          to={queue("at_risk")}
          tone={data.sla.open.at_risk > 0 ? "warn" : undefined}
        />
        <Stat label="On track" value={data.sla.open.on_track} />
        <Stat label="Paused" value={data.sla.open.paused} hint="waiting for requester" />
      </div>

      <h2 className="section-title">Last {days} days</h2>
      <div className="stat-grid">
        <Stat label="Tickets created" value={data.totals.created} />
        <Stat label="Resolved" value={data.totals.resolved} />
        <Stat
          label="SLA met"
          value={pct(data.sla.finished.met_rate)}
          hint={`${data.sla.finished.met} met, ${data.sla.finished.missed} missed`}
        />
        <Stat
          label="Avg. time to resolve"
          value={hours(data.resolution.avg_hours)}
          hint={`median ${hours(data.resolution.median_hours)}`}
        />
        <Stat label="AI triaged" value={`${data.totals.triaged} of ${data.totals.created}`} />
      </div>
      <p className="muted">
        SLA targets in business days: urgent {data.sla.targets.urgent}, high {data.sla.targets.high},
        medium {data.sla.targets.medium}, low {data.sla.targets.low}. Business hours only (
        {data.sla.timezone}).
      </p>

      <div className="card">
        <h2>Tickets per day (UTC)</h2>
        <DailyChart points={data.daily} />
      </div>

      <div className="two-col">
        <BarList title="Status right now" data={data.by_status_now} />
        <BarList title="Priority (created in period)" data={data.by_priority} />
        <BarList title="Category (created in period)" data={data.by_category} />
      </div>

      {ss && (
      <div className="card">
        <h2>Self-service</h2>
        <div className="stat-grid">
          <Stat label="Help questions" value={ss.asked} />
          <Stat label="Got a guide" value={pct(ss.answer_rate)} />
          <Stat label="Self-service solved" value={pct(ss.deflection_rate)} hint="self-reported, estimate" />
        </div>
        <p>
          {ss.asked} questions: {ss.answered} matched a guide, {ss.no_match} had no match.{" "}
          {ss.feedback_yes + ss.feedback_no} people answered "Did this solve it?": {ss.feedback_yes} yes,{" "}
          {ss.feedback_no} no ({pct(ss.solved_rate_of_responses)} of those who answered said yes).
        </p>
        <p className="muted">
          Solved rate counts only people who clicked a button, so it is an estimate rather than a measurement.
        </p>
        {data.articles.length > 0 && (
          <table>
            <thead>
              <tr>
                <th>Guide</th>
                <th>Helped</th>
                <th>Not helped</th>
                <th>Helpful rate</th>
              </tr>
            </thead>
            <tbody>
              {data.articles.map((a) => (
                <tr key={a.id}>
                  <td>{a.title}</td>
                  <td>{a.yes}</td>
                  <td>{a.no}</td>
                  <td>{pct(a.helped_rate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      )}
      {data.records && (
      <div className="card">
        <h2>Problems and changes (now)</h2>
        <div className="stat-grid">
          <Stat label="Open problems" value={data.records.open_problems} />
          <Stat label="Known errors" value={data.records.known_errors} />
          <Stat label="Awaiting approval" value={data.records.awaiting_approval} />
          <Stat label="Upcoming changes" value={data.records.upcoming_changes} />
          <Stat label="Open emergencies" value={data.records.open_emergencies} />
        </div>
      </div>
      )}
      {isAdmin && (
      <div className="card">
        <h2>Knowledge gaps</h2>
        <p className="muted">
          Checks your most recent tickets (up to 100) against the guides and lists topics with no good match.
        </p>
        <button onClick={() => void findGaps()} disabled={gapsBusy}>
          {gapsBusy ? "Checking…" : "Find knowledge gaps"}
        </button>
        {gapsError && <p className="error">{gapsError}</p>}
        {gaps && (
          <>
            <p>
              {gaps.checked} tickets checked, {gaps.uncovered} without a good guide (coverage {pct(gaps.coverage_rate)}).
            </p>
            {gaps.groups.length === 0 ? (
              <p className="muted">Nothing to write right now.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Category</th>
                    <th>Tickets</th>
                    <th>Share</th>
                    <th>Examples</th>
                  </tr>
                </thead>
                <tbody>
                  {gaps.groups.map((g) => (
                    <tr key={g.category}>
                      <td>{g.category}</td>
                      <td>{g.count}</td>
                      <td>{pct(g.share)}</td>
                      <td>{g.examples.join(" · ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </div>
      )}
    </>
  );
}