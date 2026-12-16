import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import OutboxEvent, Ticket
from app.services import triage_service
from app.services.webhook_signing import sign, verify
from app.workers import outbox_worker

SECRET = "test-secret"


@pytest.fixture(autouse=True)
def webhook_settings(monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    monkeypatch.setattr(settings, "webhook_secret", SECRET)
    monkeypatch.setattr(settings, "webhook_token", "test-token")
    monkeypatch.setattr(
        settings, "outbox_events", "ticket.created,ticket.updated,ticket.resolved,ticket.urgent"
    )
    monkeypatch.setattr(settings, "outbox_max_attempts", 3)


def events(db):
    db.expire_all()
    return list(db.scalars(select(OutboxEvent).order_by(OutboxEvent.id)))


def add_event(db, **overrides):
    values = dict(
        channel="webhook",
        event_type="ticket.created",
        payload={"event_id": "e1", "ticket": {"id": 1}},
        next_attempt_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    values.update(overrides)
    event = OutboxEvent(**values)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def create_ticket(client, headers, title="VPN is down"):
    response = client.post(
        "/tickets",
        json={"title": title, "description": "Timeout error, cannot connect"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def failing(event):
    raise outbox_worker.DeliveryError("HTTP 500")


# --- signing -------------------------------------------------------------


def test_signature_roundtrip_and_tampering():
    body = b'{"a":1}'
    ts = str(int(time.time()))
    signature = sign(ts, body, SECRET)
    assert signature.startswith("sha256=")
    assert verify(ts, body, signature, SECRET)
    assert not verify(ts, b'{"a":2}', signature, SECRET)
    assert not verify(ts, body, signature, "wrong-secret")


def test_old_or_malformed_requests_are_rejected():
    body = b"{}"
    old = str(int(time.time()) - 3600)
    assert not verify(old, body, sign(old, body, SECRET), SECRET)
    assert not verify("abc", body, "sha256=x", SECRET)
    assert not verify(None, body, None, SECRET)


# --- events are queued ------------------------------------------------------


def test_created_event_is_queued(client, db, make_user, auth_headers):
    make_user("user@example.com")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    rows = events(db)
    assert [r.event_type for r in rows] == ["ticket.created"]
    assert rows[0].channel == "webhook"
    assert rows[0].status == "pending"
    assert rows[0].payload["ticket"]["id"] == ticket["id"]
    assert rows[0].payload["event_id"]
    assert "description" not in rows[0].payload["ticket"]


def test_nothing_is_queued_without_a_webhook_url(client, db, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "")
    make_user("user@example.com")
    create_ticket(client, auth_headers("user@example.com"))
    assert events(db) == []


def test_disabled_event_types_are_not_queued(client, db, make_user, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "outbox_events", "ticket.urgent")
    make_user("user@example.com")
    create_ticket(client, auth_headers("user@example.com"))
    assert events(db) == []


def test_resolving_queues_updated_and_resolved(client, db, make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    response = client.patch(
        f"/tickets/{ticket['id']}",
        json={"status": "resolved", "resolution_code": "solution_provided"},
        headers=auth_headers("agent@example.com"),
    )
    assert response.status_code == 200
    rows = events(db)
    assert [r.event_type for r in rows] == ["ticket.created", "ticket.updated", "ticket.resolved"]
    assert rows[1].payload["changes"]["status"] == {"from": "new", "to": "resolved"}


def test_urgent_priority_queues_an_urgent_event(client, db, make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    client.patch(
        f"/tickets/{ticket['id']}",
        json={"priority": "urgent"},
        headers=auth_headers("agent@example.com"),
    )
    assert [r.event_type for r in events(db)] == [
        "ticket.created",
        "ticket.updated",
        "ticket.urgent",
    ]


def test_an_update_that_changes_nothing_queues_nothing(client, db, make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    ticket = create_ticket(client, auth_headers("user@example.com"))
    client.patch(
        f"/tickets/{ticket['id']}",
        json={"status": "new"},
        headers=auth_headers("agent@example.com"),
    )
    assert [r.event_type for r in events(db)] == ["ticket.created"]


def test_ai_urgent_queues_an_event_marked_as_ai(db, make_user, session_factory, monkeypatch):
    user = make_user("user@example.com")
    ticket = Ticket(title="Everything is down", description="Nobody can work", requester_id=user.id)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    monkeypatch.setattr(settings, "ai_can_set_urgent", True)
    monkeypatch.setattr(
        triage_service,
        "call_llm_structured",
        lambda **kw: {
            "category": "network",
            "priority": "urgent",
            "summary": "Outage.",
            "certainty": "high",
        },
    )
    triage_service.run_triage(ticket.id, session_factory)
    rows = events(db)
    assert [r.event_type for r in rows] == ["ticket.urgent"]
    assert rows[0].payload["changes"]["priority"]["by"] == "ai"


# --- the worker -------------------------------------------------------------


def test_successful_delivery_marks_sent(db, session_factory, monkeypatch):
    event = add_event(db)
    monkeypatch.setattr(outbox_worker, "deliver", lambda e: None)
    assert outbox_worker.process_one(session_factory) is True
    db.refresh(event)
    assert event.status == "sent"
    assert event.sent_at is not None
    assert outbox_worker.process_one(session_factory) is False


def test_failure_schedules_a_retry(db, session_factory, monkeypatch):
    event = add_event(db)
    monkeypatch.setattr(outbox_worker, "deliver", failing)
    outbox_worker.process_one(session_factory)
    db.refresh(event)
    assert event.status == "pending"
    assert event.retry_count == 1
    assert event.last_error == "HTTP 500"
    assert event.next_attempt_at > datetime.now(timezone.utc) + timedelta(seconds=20)
    assert outbox_worker.process_one(session_factory) is False  # not due yet


def test_gives_up_after_max_attempts(db, session_factory, monkeypatch):
    event = add_event(db)
    monkeypatch.setattr(outbox_worker, "deliver", failing)
    for _ in range(settings.outbox_max_attempts):
        event.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
        outbox_worker.process_one(session_factory)
        db.refresh(event)
    assert event.status == "failed"
    assert event.retry_count == settings.outbox_max_attempts


def test_only_pending_due_events_are_processed(db, session_factory, monkeypatch):
    monkeypatch.setattr(outbox_worker, "deliver", lambda e: None)
    add_event(db, status="sent")
    add_event(db, status="failed")
    add_event(db, next_attempt_at=datetime.now(timezone.utc) + timedelta(hours=1))
    assert outbox_worker.process_one(session_factory) is False


def test_unexpected_errors_become_retries_not_crashes(db, session_factory, monkeypatch):
    event = add_event(db)

    def explode(e):
        raise RuntimeError("secret details")

    monkeypatch.setattr(outbox_worker, "deliver", explode)
    outbox_worker.process_one(session_factory)
    db.refresh(event)
    assert event.retry_count == 1
    assert event.last_error == "RuntimeError"  # the class name only, never the message


def test_webhook_request_is_signed(db, monkeypatch):
    event = add_event(db)
    seen = {}

    class Response:
        status_code = 200

    def fake_post(url, content, headers, timeout):
        seen.update(url=url, content=content, headers=headers)
        return Response()

    monkeypatch.setattr(outbox_worker.httpx, "post", fake_post)
    outbox_worker.deliver_webhook(event)
    headers = seen["headers"]
    assert seen["url"] == "http://receiver.test/hook"
    assert headers["X-Webhook-Token"] == "test-token"
    assert headers["X-Event-Type"] == "ticket.created"
    assert verify(headers["X-Timestamp"], seen["content"], headers["X-Signature"], SECRET)
    assert json.loads(seen["content"])["event_id"] == "e1"


def test_bad_responses_and_network_errors_raise(db, monkeypatch):
    event = add_event(db)

    class ServerError:
        status_code = 500

    monkeypatch.setattr(outbox_worker.httpx, "post", lambda *a, **k: ServerError())
    with pytest.raises(outbox_worker.DeliveryError):
        outbox_worker.deliver_webhook(event)

    def boom(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(outbox_worker.httpx, "post", boom)
    with pytest.raises(outbox_worker.DeliveryError):
        outbox_worker.deliver_webhook(event)


def test_unknown_channel_is_an_error(db):
    event = add_event(db, channel="pigeon")
    with pytest.raises(outbox_worker.DeliveryError):
        outbox_worker.deliver(event)


# --- the admin endpoints -----------------------------------------------------


def test_outbox_summary_is_admin_only(client, db, make_user, auth_headers):
    make_user("agent@example.com", role="agent")
    make_user("admin@example.com", role="admin")
    add_event(db, status="failed", last_error="HTTP 500", retry_count=3)
    assert (
        client.get("/integrations/outbox", headers=auth_headers("agent@example.com")).status_code
        == 403
    )
    body = client.get("/integrations/outbox", headers=auth_headers("admin@example.com")).json()
    assert body["counts"] == {"failed": 1}
    assert body["failed"][0]["last_error"] == "HTTP 500"


def test_failed_events_can_be_retried(client, db, make_user, auth_headers):
    make_user("admin@example.com", role="admin")
    admin = auth_headers("admin@example.com")
    failed = add_event(db, status="failed", retry_count=3)
    sent = add_event(db, status="sent")
    assert client.post(f"/integrations/outbox/{failed.id}/retry", headers=admin).status_code == 200
    db.refresh(failed)
    assert failed.status == "pending"
    assert failed.retry_count == 0
    assert client.post(f"/integrations/outbox/{sent.id}/retry", headers=admin).status_code == 409
    assert client.post("/integrations/outbox/99999/retry", headers=admin).status_code == 404
