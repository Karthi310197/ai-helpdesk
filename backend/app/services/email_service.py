import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from app.core.config import settings


def _one_line(text: str, limit: int = 150) -> str:
    """Header values must be a single line. Ticket titles are user input."""
    return " ".join(str(text).split())[:limit]


def _first_name(name: str) -> str:
    parts = str(name).split()
    return parts[0] if parts else "there"


def build_message(payload: dict) -> EmailMessage:
    """Plain-text email for a ticket event. The ticket description is never included."""
    event_type = payload["event_type"]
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
