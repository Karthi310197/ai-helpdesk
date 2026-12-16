import smtplib
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import OutboxEvent
from app.services import email_service
from app.workers import outbox_worker


@pytest.fixture(autouse=True)
def email_settings(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "smtp_port", 1025)
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_from", "helpdesk@example.com")
    monkeypatch.setattr(settings, "staff_notify_email", "agents@example.com")
    monkeypatch.setattr(settings, "app_base_url", "http://localhost:5173")
    monkeypatch.setattr(settings, "webhook_url", "")
    monkeypatch.setattr(
        settings, "outbox_events", "ticket.created,ticket.updated,ticket.resolved,ticket.urgent"
    )


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port
        self.sent, self.calls = [], []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, message):
        self.sent.append(message)


@pytest.fixture()
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def sample_payload(
    event_type="ticket.created", title="VPN down", to="alex@example.com", changes=None
):
    return {
        "event_id": "e1",
        "event_type": event_type,
        "occurred_at": "2026-12-15T00:00:00+00:00",
        "ticket": {
            "id": 7,
            "title": title,
            "status": "new",
            "priority": "medium",
            "category": None,
            "requester_name": "Alex Example",
            "requester_email": "alex@example.com",
            "assignee_name": None,
            "created_at": None,
            "resolved_at": None,
        },
        "changes": changes or {},
        "to": to,
    }


def email_events(db):
    db.expire_all()
    return list(
        db.scalars(
            select(OutboxEvent).where(OutboxEvent.channel == "email").order_by(OutboxEvent.id)
        )
    )


def create_ticket(client, headers):
    response = client.post(
        "/tickets",
        json={"title": "Monitor flickers", "description": "Every few seconds"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def patch(client, headers, ticket_id, body):
    assert client.patch(f"/tickets/{ticket_id}", json=body, headers=headers).status_code == 200


# --- queueing -----------------------------------------------------------------


def test_created_queues_an_email_to_the_requester(client, db, make_user, auth_headers):
    make_user("user@example.com")
    create_ticket(client, auth_headers("user@example.com"))
    rows = email_events(db)
    assert [(e.event_type, e.payload["to"]) for e in rows] == [
        ("ticket.created", "user@example.com")
    ]


def test_urgent_and_resolved_emails_go_to_the_right_people(client, db, make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    agent = auth_headers("agent@example.com")
    patch(client, agent, ticket["id"], {"priority": "urgent"})
    patch(
        client, agent, ticket["id"], {"status": "resolved", "resolution_code": "solution_provided"}
    )
    assert [(e.event_type, e.payload["to"]) for e in email_events(db)] == [
        ("ticket.created", "user@example.com"),
        ("ticket.urgent", "agents@example.com"),
        ("ticket.resolved", "user@example.com"),
    ]


def test_plain_updates_send_no_email(client, db, make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    patch(client, auth_headers("agent@example.com"), ticket["id"], {"priority": "high"})
    assert [e.event_type for e in email_events(db)] == ["ticket.created"]


def test_no_staff_address_means_no_urgent_email(client, db, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "staff_notify_email", "")
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    patch(client, auth_headers("agent@example.com"), ticket["id"], {"priority": "urgent"})
    assert [e.event_type for e in email_events(db)] == ["ticket.created"]


def test_email_is_off_without_an_smtp_host(client, db, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    make_user("user@example.com")
    create_ticket(client, auth_headers("user@example.com"))
    assert email_events(db) == []


def test_disabled_event_types_send_no_email(client, db, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "outbox_events", "ticket.urgent")
    make_user("user@example.com")
    create_ticket(client, auth_headers("user@example.com"))
    assert email_events(db) == []


def test_webhook_and_email_can_both_be_queued(client, db, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    make_user("user@example.com")
    create_ticket(client, auth_headers("user@example.com"))
    db.expire_all()
    channels = sorted(e.channel for e in db.scalars(select(OutboxEvent)))
    assert channels == ["email", "webhook"]


# --- the message ---------------------------------------------------------------


def test_created_message_content():
    message = email_service.build_message(sample_payload())
    body = message.get_content()
    assert message["To"] == "alex@example.com"
    assert message["From"] == "helpdesk@example.com"
    assert "#7" in message["Subject"]
    assert "Hi Alex," in body
    assert "http://localhost:5173/tickets/7" in body


def test_subject_cannot_be_used_for_header_injection():
    message = email_service.build_message(sample_payload(title="VPN\r\nBcc: evil@example.com"))
    assert "\n" not in str(message["Subject"]) and "\r" not in str(message["Subject"])
    assert message["Bcc"] is None


def test_urgent_email_flags_ai_priority():
    changes = {"priority": {"from": "medium", "to": "urgent", "by": "ai"}}
    message = email_service.build_message(
        sample_payload("ticket.urgent", to="agents@example.com", changes=changes)
    )
    assert message["Subject"].startswith("[URGENT]")
    assert "AI triage" in message.get_content()
    human = email_service.build_message(sample_payload("ticket.urgent", to="agents@example.com"))
    assert "AI triage" not in human.get_content()


def test_events_without_a_template_are_rejected():
    with pytest.raises(ValueError):
        email_service.build_message(sample_payload("ticket.updated"))


# --- sending -------------------------------------------------------------------


def test_send_uses_the_configured_server(fake_smtp):
    email_service.send_email(sample_payload())
    smtp = fake_smtp.instances[0]
    assert (smtp.host, smtp.port) == ("mailpit", 1025)
    assert len(smtp.sent) == 1
    assert smtp.calls == []  # no TLS or login for the local test inbox


def test_send_logs_in_with_tls_when_credentials_are_set(fake_smtp, monkeypatch):
    monkeypatch.setattr(settings, "smtp_username", "bot")
    monkeypatch.setattr(settings, "smtp_password", "pw")
    email_service.send_email(sample_payload())
    assert fake_smtp.instances[0].calls == ["starttls", ("login", "bot")]


# --- the worker ----------------------------------------------------------------


def add_email_event(db, payload=None):
    event = OutboxEvent(
        channel="email",
        event_type="ticket.created",
        payload=payload if payload is not None else sample_payload(),
        next_attempt_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def test_worker_sends_queued_email(db, session_factory, fake_smtp):
    event = add_email_event(db)
    assert outbox_worker.process_one(session_factory) is True
    db.refresh(event)
    assert event.status == "sent"
    assert len(fake_smtp.instances[0].sent) == 1


def test_smtp_failure_becomes_a_retry(db, session_factory, monkeypatch):
    def refuse(payload):
        raise OSError("refused")

    monkeypatch.setattr(outbox_worker, "send_email", refuse)
    event = add_email_event(db)
    outbox_worker.process_one(session_factory)
    db.refresh(event)
    assert event.status == "pending"
    assert event.retry_count == 1
    assert event.last_error == "OSError"


def test_malformed_email_event_is_a_retry_with_a_clear_error(db, session_factory, fake_smtp):
    event = add_email_event(db, payload={"event_type": "ticket.created"})
    outbox_worker.process_one(session_factory)
    db.refresh(event)
    assert event.retry_count == 1
    assert event.last_error == "InvalidMessage"


def test_worker_needs_an_smtp_host(db, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    event = add_email_event(db)
    outbox_worker.process_one(session_factory)
    db.refresh(event)
    assert event.last_error == "SMTP_HOST is not set"


def test_smtp_exceptions_are_handled(db, monkeypatch):
    def fail(payload):
        raise smtplib.SMTPServerDisconnected("gone")

    monkeypatch.setattr(outbox_worker, "send_email", fail)
    with pytest.raises(outbox_worker.DeliveryError):
        outbox_worker.deliver_email(OutboxEvent(channel="email", event_type="x", payload={}))
