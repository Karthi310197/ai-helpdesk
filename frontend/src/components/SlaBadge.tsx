import type { SlaInfo, SlaState } from "../api";

const LABELS: Record<SlaState, string> = {
  none: "No SLA",
  on_track: "On track",
  at_risk: "At risk",
  breached: "Breached",
  paused: "Paused",
  met: "Met",
  missed: "Missed",
};

export default function SlaBadge({ sla }: { sla: SlaInfo | null }) {
  if (!sla || sla.state === "none") return <span className="muted">–</span>;
  return <span className={`badge sla-${sla.state}`}>{LABELS[sla.state]}</span>;
}