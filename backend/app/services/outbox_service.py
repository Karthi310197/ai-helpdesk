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
    """What leaves the system. The description, contact phone and resolution note are
    deliberately NOT included."""
    return {
        "event_id": uuid.uuid4().hex,
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "ticket": {
            "id": ticket.id,
            "number": ticket.number,
            "ticket_type": ticket.ticket_type,
            "title": ticket.title,
            "status": ticket.status,
            "priority": ticket.priority,
            "category": ticket.category,
            "subcategory": ticket.subcategory,
            "department": ticket.department.name if ticket.department else None,
            "requester_name": ticket.requester.name,
            "requester_email": ticket.requester.email,
            "assignee_name": ticket.assignee.name if ticket.assignee else None,
            "resolution_code": ticket.resolution_code,
            "created_at": _iso(ticket.created_at),
            "resolved_at": _iso(ticket.resolved_at),
        },
        "changes": changes or {},
    }


EMAIL_RECIPIENTS = {
    "ticket.created": "requester",
    "ticket.resolved": "requester",
    "ticket.urgent": "staff",
}


def _email_recipient(ticket: Ticket, event_type: str) -> str | None:
    kind = EMAIL_RECIPIENTS.get(event_type)
    if kind == "requester":
        return ticket.requester.email
    if kind == "staff":
        return settings.staff_notify_email or None
    return None


def record_ticket_events(
    db: Session, ticket: Ticket, event_types: list[str], changes: dict | None = None
) -> None:
    """Queue events in the CURRENT transaction. The caller commits, so ticket and events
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
        if settings.smtp_host:
            recipient = _email_recipient(ticket, event_type)
            if recipient:
                payload = ticket_payload(ticket, event_type, changes)
                payload["to"] = recipient
                db.add(OutboxEvent(channel="email", event_type=event_type, payload=payload))
