import { useEffect, useState } from "react";
import { api, CHANNEL_LABELS, type Interaction } from "../api";

export default function TicketInteractions({ ticketId }: { ticketId: number }) {
  const [items, setItems] = useState<Interaction[]>([]);

  useEffect(() => {
    let cancelled = false;
    api
      .listInteractions({ ticket_id: ticketId, page_size: 100 })
      .then((result) => {
        if (!cancelled) setItems(result.items);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [ticketId]);

  if (items.length === 0) return null;
  return (
    <div className="card">
      <h2>Interactions</h2>
      {items.map((i) => (
        <p key={i.id}>
          <strong>{CHANNEL_LABELS[i.channel]}</strong> from {i.caller.name}
          <br />
          <span className="muted">
            {i.number} · {new Date(i.created_at).toLocaleString()} · logged by {i.logged_by.name}
          </span>
        </p>
      ))}
    </div>
  );
}
