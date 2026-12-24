import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import settings

STAFF_ROLES = ("agent", "admin")


def _one_line(text: str, limit: int = 150) -> str:
    """Header values must be a single line. Ticket titles and names are user input."""
    return " ".join(str(text).split())[:limit]


def _first_name(name: str) -> str:
    parts = str(name).split()
    return parts[0] if parts else "there"


def _excerpt(text: str, limit: int = 500) -> str:
    return str(text).strip()[:limit]


CHANGE_SUBJECTS = {
    "change.approval_requested": "approval needed",
    "change.approved": "approved",
    "change.rejected": "rejected",
}


def _build_change_message(payload: dict) -> EmailMessage:
    event_type = payload["event_type"]
    if event_type not in CHANGE_SUBJECTS:
        raise ValueError(f"No email template for {event_type}")
    change = payload["change"]
    number = _one_line(change["number"], 20)
    title = _one_line(change["title"])
    prefix = "[EMERGENCY]" if change["change_type"] == "emergency" else "[Helpdesk]"
    body = (
        f"{number} {title}\n\n"
        f"Status: {CHANGE_SUBJECTS[event_type]}\n"
        f"Type: {change['change_type']}, risk: {change['risk']}\n"
        f"Planned: {change['planned_start']} to {change['planned_end']}\n"
    )
    if payload.get("note"):
        body += f"\nNote:\n{_excerpt(payload['note'])}\n"
    body += f"\nOpen it: {settings.app_base_url.rstrip('/')}/changes/{change['id']}\n"

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = payload["to"]
    message["Subject"] = f"{prefix} {number} {CHANGE_SUBJECTS[event_type]}: {title}"
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain="helpdesk.local")
    message.set_content(body)
    return message


def build_message(payload: dict) -> EmailMessage:
    """Plain-text email for a ticket event. The ticket description is never included."""
    event_type = payload["event_type"]
    if event_type.startswith("change."):
        return _build_change_message(payload)
    ticket = payload["ticket"]
    changes = payload.get("changes") or {}
    link = f"{settings.app_base_url.rstrip('/')}/tickets/{ticket['id']}"
    title = _one_line(ticket["title"])
    label = _one_line(ticket.get("number") or f"#{ticket['id']}", 20)
    ref = f"{label} {title}"

    if event_type == "ticket.created":
        subject = f"[Helpdesk] {label} received: {title}"
        body = (
            f"Hi {_first_name(ticket['requester_name'])},\n\n"
            "We have received your ticket and will look at it soon.\n\n"
            f"Ticket: {ref}\n"
            f"Status: {ticket['status']}\n"
            f"Priority: {ticket['priority']}\n\n"
            f"You can follow it here: {link}\n"
        )
    elif event_type == "ticket.resolved":
        subject = f"[Helpdesk] {label} resolved: {title}"
        body = (
            f"Hi {_first_name(ticket['requester_name'])},\n\n"
            f"Your ticket has been marked as resolved.\n\nTicket: {ref}\n\n"
            f"If the problem is not fixed, open the ticket and add a comment: {link}\n"
        )
    elif event_type == "ticket.urgent":
        subject = f"[URGENT] {label}: {title}"
        body = (
            "A ticket was marked urgent.\n\n"
            f"Ticket: {ref}\n"
            f"Requested by: {ticket['requester_name']} ({ticket['requester_email']})\n"
            f"Status: {ticket['status']}\n\n"
            f"Open it: {link}\n"
        )
        if (changes.get("priority") or {}).get("by") == "ai":
            body += (
                "\nNote: the AI triage suggested this priority. Please verify it before acting.\n"
            )
    elif event_type == "ticket.commented":
        comment = payload["comment"]
        author = _one_line(comment["author_name"], 60)
        text = _excerpt(comment["body"])
        if comment.get("author_role") in STAFF_ROLES:
            subject = f"[Helpdesk] {label}: new reply from support"
            body = (
                f"Hi {_first_name(ticket['requester_name'])},\n\n"
                f"{author} from support replied to your ticket.\n\n"
                f"Ticket: {ref}\n\n---\n{text}\n---\n\n"
                f"Reply here: {link}\n"
            )
        else:
            subject = f"[Helpdesk] {label}: new comment from {author}"
            body = (
                f"{author} added a comment to a ticket.\n\n"
                f"Ticket: {ref}\n\n---\n{text}\n---\n\n"
                f"Open it: {link}\n"
            )
    elif event_type == "ticket.self_resolved":
        note = _excerpt(payload.get("note") or "")
        subject = f"[Helpdesk] {label} resolved by the requester: {title}"
        body = (
            f"{ticket['requester_name']} says they resolved this ticket themselves.\n\n"
            f"Ticket: {ref}\n"
        )
        if note:
            body += f"\nTheir note:\n---\n{note}\n---\n"
        body += f"\nIf the problem is not actually fixed, you can reopen it: {link}\n"
    elif event_type == "ticket.escalated":
        escalation = payload.get("escalation") or {}
        level = int(escalation.get("level", 1))
        reason = _excerpt(escalation.get("reason") or "No reason given")
        subject = f"[ESCALATION L{level}] {label}: {title}"
        body = (
            f"A ticket was escalated to level {level}.\n\n"
            f"Ticket: {ref}\n"
            f"Priority: {ticket['priority']}\n"
            f"Status: {ticket['status']}\n"
            f"Assigned to: {ticket.get('assignee_name') or 'nobody yet'}\n\n"
            f"Reason:\n{reason}\n\n"
            f"Open it: {link}\n"
        )

    elif event_type in ("ticket.sla_warning", "ticket.sla_breached"):
        sla = payload.get("sla") or {}
        due = _one_line(sla.get("due") or "unknown", 40)
        if event_type == "ticket.sla_warning":
            subject = f"[SLA WARNING] {label}: {title}"
            intro = "This ticket is close to its SLA due time."
        else:
            subject = f"[SLA BREACHED] {label}: {title}"
            intro = "This ticket has passed its SLA due time."
        body = (
            f"{intro}\n\n"
            f"Ticket: {ref}\n"
            f"SLA due: {due}\n"
            f"Status: {ticket['status']}\n"
            f"Priority: {ticket['priority']}\n"
            f"Assigned to: {ticket.get('assignee_name') or 'nobody yet'}\n"
        )
        if event_type == "ticket.sla_breached" and sla.get("escalated_to_level"):
            body += f"\nIt was escalated automatically to level {int(sla['escalated_to_level'])}.\n"
        body += f"\nOpen it: {link}\n"
    else:
        raise ValueError(f"No email template for {event_type}")

    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = payload["to"]
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=False)
    message["Message-ID"] = make_msgid(domain="helpdesk.local")
    message.set_content(body)
    return message


def send_email(payload: dict) -> None:
    message = build_message(payload)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_username:  # a real mail server needs TLS and a login
            smtp.starttls()
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
