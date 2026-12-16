import { useState } from "react";
import { api } from "../api";

const MAX_LEVEL = 2;

export default function EscalatePanel({
  ticketId,
  level,
  closed,
  onDone,
}: {
  ticketId: number;
  level: number;
  closed: boolean;
  onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api.escalate(ticketId, reason.trim());
      setOpen(false);
      setReason("");
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not escalate");
    } finally {
      setBusy(false);
    }
  }

  let body;
  if (closed) {
    body = <p className="muted">Resolved or closed tickets cannot be escalated.</p>;
  } else if (level >= MAX_LEVEL) {
    body = <p className="muted">This ticket is at the highest escalation level.</p>;
  } else if (!open) {
    body = (
      <button className="secondary" onClick={() => setOpen(true)}>
        Escalate to level {level + 1}
      </button>
    );
  } else {
    body = (
      <>
        <label>
          Reason (required, kept as an internal note)
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            rows={3}
            maxLength={1000}
            placeholder="Why does this need more attention?"
          />
        </label>
        {error && <p className="error">{error}</p>}
        <div className="row">
          <button disabled={busy || reason.trim().length < 5} onClick={() => void confirm()}>
            {busy ? "Escalating…" : `Escalate to level ${level + 1}`}
          </button>
          <button className="secondary" disabled={busy} onClick={() => setOpen(false)}>
            Cancel
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="card">
      <h2>Escalation</h2>
      <p>
        Level {level} of {MAX_LEVEL}
        {level === 0 ? " (not escalated)" : ""}
      </p>
      {body}
    </div>
  );
}