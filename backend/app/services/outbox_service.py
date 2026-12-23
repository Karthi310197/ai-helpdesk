import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Comment, OutboxEvent, Ticket, User

STAFF_ROLES = ("agent", "admin")
EXCERPT_CHARS = 500

# Who gets an email for each event. Comment emails are handled in record_comment_event
EMAIL_RECIPIENTS = {
    "ticket.created": "requester",
    "ticket.resolved": "requester",
    "ticket.urgent": "staff",
    "ticket.self_resolved": "assignee_or_staff",
    "ticket.escalated": "escalation",
    "ticket.sla_warning": "assignee_or_staff",
    "ticket.sla_breached": "assignee_or_staff",
}


def enabled_events() -> set[str]:
    return {e.strip() for e in settings.outbox_events.split(",") if e.strip()}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def ticket_payload(ticket: Ticket, event_type: str, changes: dict | None = None) -> dict:
    """What leaves the system. The description, contact phone, resolution note and
    comment text are deliberately NOT included."""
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
            "escalation_level": ticket.escalation_level,
            "created_at": _iso(ticket.created_at),
            "resolved_at": _iso(ticket.resolved_at),
            "sla_due_at": _iso(ticket.sla_due_at),
        },
        "changes": changes or {},
    }


def _assignee_or_staff(ticket: Ticket) -> str | None:
    if ticket.assignee is not None and ticket.assignee.email:
        return ticket.assignee.email
    return settings.staff_notify_email or None


def _escalation_address(level: int) -> str | None:
    chosen = settings.escalation_level1_email if level <= 1 else settings.escalation_level2_email
    return chosen or settings.staff_notify_email or None


def _email_recipient(ticket: Ticket, event_type: str) -> str | None:
    kind = EMAIL_RECIPIENTS.get(event_type)
    if kind == "requester":
        return ticket.requester.email
    if kind == "staff":
        return settings.staff_notify_email or None
    if kind == "assignee_or_staff":
        return _assignee_or_staff(ticket)
    if kind == "escalation":
        return _escalation_address(ticket.escalation_level)
    return None


def record_ticket_events(
    db: Session,
    ticket: Ticket,
    event_types: list[str],
    changes: dict | None = None,
    *,
    skip_email: frozenset[str] | set[str] = frozenset(),
    email_extra: dict | None = None,
) -> None:
    """Queue events in the CURRENT transaction. The caller commits, so ticket and events
    are saved together or not at all. `email_extra` is added to email payloads only."""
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
        if settings.smtp_host and event_type not in skip_email:
            recipient = _email_recipient(ticket, event_type)
            if recipient:
                payload = ticket_payload(ticket, event_type, changes)
                payload["to"] = recipient
                if email_extra:
                    payload.update(email_extra)
                db.add(OutboxEvent(channel="email", event_type=event_type, payload=payload))


def record_comment_event(db: Session, ticket: Ticket, comment: Comment, author: User) -> None:
    """Queue the 'someone commented' event. Internal notes never leave the system."""
    event_type = "ticket.commented"
    if comment.is_internal or event_type not in enabled_events():
        return
    changes = {"comment": {"id": comment.id, "author_role": author.role}}
    if settings.webhook_url:
        db.add(
            OutboxEvent(
                channel="webhook",
                event_type=event_type,
                payload=ticket_payload(ticket, event_type, changes),
            )
        )
    if settings.smtp_host:
        if author.role in STAFF_ROLES:
            recipient = ticket.requester.email
        else:
            recipient = _assignee_or_staff(ticket)
        # Nobody is emailed about their own comment
        if recipient and recipient.strip().lower() != author.email.strip().lower():
            payload = ticket_payload(ticket, event_type, changes)
            payload["to"] = recipient
            payload["comment"] = {
                "author_name": author.name,
                "author_role": author.role,
                "body": comment.body[:EXCERPT_CHARS],
            }
            db.add(OutboxEvent(channel="email", event_type=event_type, payload=payload))
