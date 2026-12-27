import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, resolutionLabel, type SimilarTicket } from "../api";

export default function SimilarTickets({ ticketId }: { ticketId: number }) {
  const [items, setItems] = useState<SimilarTicket[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .similarTickets(ticketId)
      .then((result) => {
        if (!cancelled) setItems(result);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [ticketId]);

  if (!items) return null;

  return (
    <div className="card">
      <h2>Similar resolved tickets</h2>
      {items.length === 0 && <p className="muted">None found.</p>}
      {items.map((t) => (
        <div key={t.id} className="similar">
          <Link to={`/tickets/${t.id}`}>{t.title}</Link>
          <div className="ticket-sub">
            {t.number}
            {t.resolution_code && ` · ${resolutionLabel(t.resolution_code)}`}
          </div>
          {t.resolution_note && <p className="pre">{t.resolution_note}</p>}
        </div>
      ))}
    </div>
  );
}
