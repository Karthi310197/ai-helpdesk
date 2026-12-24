import { useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { api, type AnalyticsSummary, type DailyPoint, type KnowledgeGaps } from "../api";
import { useAuth } from "../auth-context";

const pct = (value: number | null): string =>
  value === null ? "–" : `${Math.round(value * 100)}%`;

function hours(value: number | null): string {
  if (value === null) return "–";
  return value < 1 ? `${Math.round(value * 60)} min` : `${value.toFixed(1)} h`;
}

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="stat">
      <div className="value">{value}</div>
      <div className="label">{label}</div>
      {hint && <div className="hint">{hint}</div>}
    </div>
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
        <div className="bar-row" key={name}>
          <span>{name}</span>
          <div className="bar-track">
            <div className="bar-fill" style={{ width: `${(value / max) * 100}%` }} />
          </div>
          <span>{value}</span>
        </div>
      ))}
    </div>
  );
}

function DailyChart({ points }: { points: DailyPoint[] }) {
  const width = 600;
  const height = 150;
  const max = Math.max(1, ...points.flatMap((p) => [p.created, p.resolved]));
  const slot = width / Math.max(points.length, 1);
  const bar = Math.max(slot * 0.38, 1);
  return (
    <svg
      viewBox={`0 0 ${width} ${height + 18}`}
      role="img"
      aria-label="Tickets created and resolved per day"
      className="daily-chart"
    >
      {points.map((p, i) => {
        const createdHeight = (p.created / max) * height;
        const resolvedHeight = (p.resolved / max) * height;
        const x = i * slot + slot * 0.1;
        return (
          <g key={p.date}>
            <title>{`${p.date}: ${p.created} created, ${p.resolved} resolved`}</title>
            <rect x={x} y={height - createdHeight} width={bar} height={createdHeight} className="bar-created" />
            <rect x={x + bar + 1} y={height - resolvedHeight} width={bar} height={resolvedHeight} className="bar-resolved" />
          </g>
        );
      })}
      <line x1="0" y1={height} x2={width} y2={height} stroke="currentColor" opacity="0.3" />
      <text x="0" y={height + 14} fontSize="10" fill="currentColor">
        {points[0]?.date}
      </text>
      <text x={width} y={height + 14} fontSize="10" textAnchor="end" fill="currentColor">
        {points[points.length - 1]?.date}
      </text>
    </svg>
  );
}

export default function Dashboard() {
  const { isStaff } = useAuth();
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
  return (
    <>
      <div className="row">
        <h1>Dashboard</h1>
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

      <div className="stat-grid">
        <Stat label="Tickets created" value={data.totals.created} />
        <Stat label="Resolved" value={data.totals.resolved} />
        <Stat label="Open right now" value={data.totals.open_now} hint="all time" />
        <Stat
          label="Avg. time to resolve"
          value={hours(data.resolution.avg_hours)}
          hint={`median ${hours(data.resolution.median_hours)}`}
        />
        <Stat label="AI triaged" value={`${data.totals.triaged} of ${data.totals.created}`} />
        <Stat label="Help questions" value={ss.asked} hint={`${pct(ss.answer_rate)} got a guide`} />
        <Stat label="Self-service solved" value={pct(ss.deflection_rate)} hint="self-reported, estimate" />
      </div>

      <div className="card">
        <h2>Tickets per day (UTC)</h2>
        <DailyChart points={data.daily} />
        <p className="legend muted">
          <span><i className="swatch created" /> Created</span>
          <span><i className="swatch resolved" /> Resolved</span>
        </p>
      </div>

      <div className="two-col">
        <BarList title="Status right now" data={data.by_status_now} />
        <BarList title="Priority (created in period)" data={data.by_priority} />
        <BarList title="Category (created in period)" data={data.by_category} />
      </div>

      <div className="card">
        <h2>Self-service</h2>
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
      <div className="card">
        <h2>SLA</h2>
        <p className="muted">
          Target: {data.sla.target_business_days} business days ({data.sla.timezone}), business hours only.
        </p>
        <div className="stat-grid">
          <Stat label="Breached (open)" value={data.sla.open.breached} />
          <Stat label="At risk (open)" value={data.sla.open.at_risk} />
          <Stat label="On track (open)" value={data.sla.open.on_track} />
          <Stat label="Paused (open)" value={data.sla.open.paused} />
          <Stat
            label="Met in period"
            value={pct(data.sla.finished.met_rate)}
            hint={`${data.sla.finished.met} met, ${data.sla.finished.missed} missed`}
          />
        </div>
      </div>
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
    </>
  );
}