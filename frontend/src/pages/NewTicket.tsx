import { useState, type FormEvent } from "react";
import { useLocation,useNavigate } from "react-router-dom";
import { api } from "../api";

export default function NewTicket() {
  const navigate = useNavigate();
  const location = useLocation();
  const prefill = (location.state ?? {}) as { title?: string; description?: string };
  const [title, setTitle] = useState(prefill.title ?? "");
  const [description, setDescription] = useState(prefill.description ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const ticket = await api.createTicket(title.trim(), description.trim());
      navigate(`/tickets/${ticket.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create ticket");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={onSubmit}>
      <h1>New ticket</h1>
      <label>
        Title
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          required
          minLength={3}
          maxLength={200}
          placeholder="e.g. VPN not connecting"
        />
      </label>
      <label>
        Describe the problem
        <textarea
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          required
          rows={8}
          maxLength={10000}
          placeholder="What happened? Any error messages? What have you tried?"
        />
      </label>
      {error && <p className="error">{error}</p>}
      <button type="submit" disabled={busy}>
        {busy ? "Submitting…" : "Submit ticket"}
      </button>
    </form>
  );
}
