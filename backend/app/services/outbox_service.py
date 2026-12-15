import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import OutboxEvent, Ticket


def enabled_events() -> set[str]:
    return {e.strip() for e in settings.outbox_events.split(",") if e.strip()}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def ticket_payload(ticket: Ticket, event_type: str, changes: dict | None = None) -> dict:
    """What leaves the system. The ticket description is deliberately NOT included."""
    return {
        "event_id": uuid.uuid4().hex,
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "ticket": {
            "id": ticket.id,
            "title": ticket.title,
            "status": ticket.status,
            "priority": ticket.priority,
            "category": ticket.category,
            "requester_name": ticket.requester.name,
            "requester_email": ticket.requester.email,
            "assignee_name": ticket.assignee.name if ticket.assignee else None,
            "created_at": _iso(ticket.created_at),
            "resolved_at": _iso(ticket.resolved_at),
        },
        "changes": changes or {},
    }


def record_ticket_events(
    db: Session, ticket: Ticket, event_types: list[str], changes: dict | None = None
) -> None:
    """Queue events in the CURRENT transaction. The caller commits, so ticket and event
    are saved together or not at all."""
    allowed = enabled_events()
    for event_type in event_types:
        if event_type not in allowed:
            continue
        if settings.webhook_url:
            db.add(
                OutboxEvent(
                    channel="webhook",
                    event_type=event_type,
                    payload=ticket_payload(ticket, event_type, changes),
                )
            )