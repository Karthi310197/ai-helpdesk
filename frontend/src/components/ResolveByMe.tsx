import { useState } from "react";
import { api } from "../api";

export default function ResolveByMe({ ticketId, onDone }: { ticketId: number; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api.resolveByMe(ticketId, note.trim() || null);
      setOpen(false);
      setNote("");
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the ticket");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card">
      <h2>Fixed it yourself?</h2>
      {!open ? (
        <>
          <p className="muted">If the problem is gone, let support know so they can stop working on it.</p>
          <button onClick={() => setOpen(true)}>I resolved this myself</button>
        </>
      ) : (
        <>
          <label>
            What fixed it? (optional)
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={3}
              maxLength={1000}
              placeholder="e.g. Restarted my laptop and it works now"
            />
          </label>
          {error && <p className="error">{error}</p>}
          <div className="row">
            <button disabled={busy} onClick={() => void confirm()}>
              {busy ? "Saving…" : "Mark as resolved"}
            </button>
            <button className="secondary" disabled={busy} onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </>
      )}
    </div>
  );
}