import type { SlaInfo } from "./api";

export function formatDue(sla: SlaInfo): string {
  if (!sla.due_at) return "–";
  return new Date(sla.due_at).toLocaleString(undefined, {
    timeZone: sla.business_timezone,
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
}

export function formatMinutes(total: number): string {
  const hours = Math.floor(total / 60);
  const minutes = Math.round(total % 60);
  if (hours === 0) return `${minutes} min`;
  return minutes === 0 ? `${hours} h` : `${hours} h ${minutes} min`;
}