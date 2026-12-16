import json

import pytest
from sqlalchemy import select

from app.api import drafts
from app.core.config import settings
from app.models import Comment, OutboxEvent
from app.services import draft_service, email_service

ALL_EVENTS = (
    "ticket.created,ticket.updated,ticket.resolved,ticket.urgent,"
    "ticket.commented,ticket.self_resolved,ticket.escalated"
)


@pytest.fixture(autouse=True)
def event_settings(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "webhook_url", "")
    monkeypatch.setattr(settings, "staff_notify_email", "agents@example.com")
    monkeypatch.setattr(settings, "escalation_level1_email", "lead@example.com")
    monkeypatch.setattr(settings, "escalation_level2_email", "manager@example.com")
    monkeypatch.setattr(settings, "outbox_events", ALL_EVENTS)
    monkeypatch.setattr(settings, "app_base_url", "http://localhost:5173")
    drafts._recent_requests.clear()


@pytest.fixture()
def people(make_user, auth_headers):
    requester = make_user("user@example.com", name="Alex Example")
    agent = make_user("agent@example.com", role="agent", name="Sam Agent")
    return {
        "requester": requester,
        "agent": agent,
        "user_h": auth_headers("user@example.com"),
        "agent_h": auth_headers("agent@example.com"),
    }


def outbox(db, channel, event_type=None):
    db.expire_all()
    rows = db.scalars(
        select(OutboxEvent).where(OutboxEvent.channel == channel).order_by(OutboxEvent.id)
    )
    return [r for r in rows if event_type is None or r.event_type == event_type]


def new_ticket(client, headers):
    response = client.post(
        "/tickets", json={"title": "Printer jam", "description": "Paper stuck"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def comment(client, headers, ticket_id, body, **extra):
    return client.post(
        f"/tickets/{ticket_id}/comments", json={"body": body, **extra}, headers=headers
    )


def resolve_by_me(client, headers, ticket_id, **body):
    return client.post(f"/tickets/{ticket_id}/resolve-by-me", json=body, headers=headers)


# --- comment emails ------------------------------------------------------------------


def test_staff_reply_emails_the_requester(client, db, people):
    tid = new_ticket(client, people["user_h"])
    assert comment(client, people["agent_h"], tid, "Please restart the printer").status_code == 201
    rows = outbox(db, "email", "ticket.commented")
    assert len(rows) == 1
    assert rows[0].payload["to"] == "user@example.com"
    assert rows[0].payload["comment"] == {
        "author_name": "Sam Agent",
        "author_role": "agent",
        "body": "Please restart the printer",
    }


def test_requester_comment_goes_to_the_assignee_or_the_staff_address(client, db, people):
    tid = new_ticket(client, people["user_h"])
    comment(client, people["user_h"], tid, "Still broken")
    client.patch(
        f"/tickets/{tid}", json={"assignee_id": people["agent"].id}, headers=people["agent_h"]
    )
    comment(client, people["user_h"], tid, "Hello?")
    recipients = [r.payload["to"] for r in outbox(db, "email", "ticket.commented")]
    assert recipients == ["agents@example.com", "agent@example.com"]


def test_authors_are_never_emailed_about_their_own_comment(client, db, people):
    tid = new_ticket(client, people["agent_h"])  # the agent is also the requester here
    assert comment(client, people["agent_h"], tid, "Note to self").status_code == 201
    assert outbox(db, "email", "ticket.commented") == []


def test_internal_notes_send_nothing(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    tid = new_ticket(client, people["user_h"])
    assert comment(client, people["agent_h"], tid, "VIP customer", internal=True).status_code == 201
    assert outbox(db, "email", "ticket.commented") == []
    assert outbox(db, "webhook", "ticket.commented") == []


def test_comment_webhooks_carry_the_role_but_never_the_text(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    tid = new_ticket(client, people["user_h"])
    comment(client, people["agent_h"], tid, "Secret fix details")
    [event] = outbox(db, "webhook", "ticket.commented")
    assert event.payload["changes"]["comment"]["author_role"] == "agent"
    assert "Secret fix details" not in json.dumps(event.payload)


def test_comment_emails_can_be_switched_off(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "outbox_events", "ticket.created")
    tid = new_ticket(client, people["user_h"])
    comment(client, people["agent_h"], tid, "Hi")
    assert outbox(db, "email", "ticket.commented") == []


# --- internal notes -----------------------------------------------------------------------


def test_users_cannot_post_internal_notes(client, db, people):
    tid = new_ticket(client, people["user_h"])
    response = comment(client, people["user_h"], tid, "sneaky", internal=True)
    assert response.status_code == 403
    db.expire_all()
    assert list(db.scalars(select(Comment))) == []


def test_requesters_never_see_internal_notes(client, people):
    tid = new_ticket(client, people["user_h"])
    comment(client, people["agent_h"], tid, "Customer is a VIP", internal=True)
    comment(client, people["agent_h"], tid, "Public reply")
    seen_by_user = client.get(f"/tickets/{tid}", headers=people["user_h"]).json()["comments"]
    assert [c["body"] for c in seen_by_user] == ["Public reply"]
    seen_by_staff = client.get(f"/tickets/{tid}", headers=people["agent_h"]).json()["comments"]
    assert [(c["body"], c["is_internal"]) for c in seen_by_staff] == [
        ("Customer is a VIP", True),
        ("Public reply", False),
    ]


def test_internal_notes_are_kept_out_of_ai_drafts(client, people, monkeypatch):
    tid = new_ticket(client, people["user_h"])
    comment(client, people["agent_h"], tid, "Customer is a VIP", internal=True)
    comment(client, people["agent_h"], tid, "Public reply")
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    seen = {}

    def fake(**kwargs):
        seen.update(kwargs)
        return {"reply": "Thanks."}

    monkeypatch.setattr(draft_service, "call_llm_structured", fake)
    assert client.post(f"/tickets/{tid}/draft-reply", headers=people["agent_h"]).status_code == 200
    assert "Customer is a VIP" not in seen["user"]
    assert "Public reply" in seen["user"]


# --- resolved by the requester ------------------------------------------------------------


def test_requester_can_resolve_their_own_ticket(client, db, people):
    tid = new_ticket(client, people["user_h"])
    response = resolve_by_me(client, people["user_h"], tid, note="Restarted it, works now")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "resolved"
    assert body["resolution_code"] == "resolved_by_user"
    assert body["resolution_note"] == "Restarted it, works now"
    assert body["resolved_at"] is not None
    detail = client.get(f"/tickets/{tid}", headers=people["agent_h"]).json()
    assert detail["comments"][-1]["body"] == "Resolved by requester. Restarted it, works now"
    assert [h["to_status"] for h in detail["status_history"]] == ["new", "resolved"]


def test_resolving_without_a_note(client, people):
    tid = new_ticket(client, people["user_h"])
    body = resolve_by_me(client, people["user_h"], tid).json()
    assert body["resolution_note"] is None
    detail = client.get(f"/tickets/{tid}", headers=people["user_h"]).json()
    assert detail["comments"][-1]["body"] == "Resolved by requester."


def test_staff_are_emailed_and_the_requester_is_not(client, db, people):
    tid = new_ticket(client, people["user_h"])
    client.patch(
        f"/tickets/{tid}", json={"assignee_id": people["agent"].id}, headers=people["agent_h"]
    )
    resolve_by_me(client, people["user_h"], tid, note="It was the cable")
    assert outbox(db, "email", "ticket.resolved") == []
    assert outbox(db, "email", "ticket.commented") == []
    [event] = outbox(db, "email", "ticket.self_resolved")
    assert event.payload["to"] == "agent@example.com"  # the assignee
    assert event.payload["note"] == "It was the cable"


def test_unassigned_self_resolve_goes_to_the_staff_address(client, db, people):
    tid = new_ticket(client, people["user_h"])
    resolve_by_me(client, people["user_h"], tid)
    [event] = outbox(db, "email", "ticket.self_resolved")
    assert event.payload["to"] == "agents@example.com"


def test_self_resolve_webhooks_have_no_note(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    tid = new_ticket(client, people["user_h"])
    resolve_by_me(client, people["user_h"], tid, note="private details")
    types = [e.event_type for e in outbox(db, "webhook")]
    assert types == ["ticket.created", "ticket.updated", "ticket.resolved", "ticket.self_resolved"]
    assert "private details" not in json.dumps([e.payload for e in outbox(db, "webhook")])


def test_only_the_requester_can_use_self_resolve(client, make_user, auth_headers, people):
    tid = new_ticket(client, people["user_h"])
    make_user("other@example.com")
    assert resolve_by_me(client, auth_headers("other@example.com"), tid).status_code == 404
    assert resolve_by_me(client, people["agent_h"], tid).status_code == 404
    assert client.post(f"/tickets/{tid}/resolve-by-me").status_code == 401


def test_cannot_resolve_twice_or_after_closing(client, people):
    tid = new_ticket(client, people["user_h"])
    assert resolve_by_me(client, people["user_h"], tid).status_code == 200
    assert resolve_by_me(client, people["user_h"], tid).status_code == 409
    other = new_ticket(client, people["user_h"])
    client.patch(
        f"/tickets/{other}",
        json={"status": "closed", "resolution_code": "solution_provided"},
        headers=people["agent_h"],
    )
    assert resolve_by_me(client, people["user_h"], other).status_code == 409


def test_self_resolve_note_length_is_limited(client, people):
    tid = new_ticket(client, people["user_h"])
    assert resolve_by_me(client, people["user_h"], tid, note="x" * 1001).status_code == 422


def test_staff_can_reopen_a_self_resolved_ticket(client, people):
    tid = new_ticket(client, people["user_h"])
    resolve_by_me(client, people["user_h"], tid)
    reopened = client.patch(
        f"/tickets/{tid}", json={"status": "open"}, headers=people["agent_h"]
    ).json()
    assert reopened["status"] == "open"
    assert reopened["resolution_code"] is None


# --- escalation ------------------------------------------------------------------------------


def test_escalation_levels_emails_and_internal_notes(client, db, people):
    tid = new_ticket(client, people["user_h"])
    url = f"/tickets/{tid}/escalate"
    first = client.post(
        url, json={"reason": "Customer waiting for two days"}, headers=people["agent_h"]
    )
    assert first.status_code == 200
    assert first.json()["escalation_level"] == 1
    assert first.json()["escalated_at"] is not None
    second = client.post(
        url, json={"reason": "Still no fix, executive affected"}, headers=people["agent_h"]
    )
    assert second.json()["escalation_level"] == 2
    third = client.post(url, json={"reason": "One more time please"}, headers=people["agent_h"])
    assert third.status_code == 409

    rows = outbox(db, "email", "ticket.escalated")
    assert [r.payload["to"] for r in rows] == ["lead@example.com", "manager@example.com"]
    assert rows[0].payload["escalation"] == {"level": 1, "reason": "Customer waiting for two days"}

    db.expire_all()
    notes = list(db.scalars(select(Comment).where(Comment.ticket_id == tid).order_by(Comment.id)))
    assert [n.body for n in notes] == [
        "Escalated to level 1: Customer waiting for two days",
        "Escalated to level 2: Still no fix, executive affected",
    ]
    assert all(n.is_internal for n in notes)
    # the requester sees the level, but never the reasons
    seen = client.get(f"/tickets/{tid}", headers=people["user_h"]).json()
    assert seen["escalation_level"] == 2
    assert seen["comments"] == []


def test_escalation_falls_back_to_the_staff_address(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "escalation_level1_email", "")
    tid = new_ticket(client, people["user_h"])
    client.post(
        f"/tickets/{tid}/escalate", json={"reason": "Needs attention"}, headers=people["agent_h"]
    )
    [row] = outbox(db, "email", "ticket.escalated")
    assert row.payload["to"] == "agents@example.com"


def test_escalation_webhooks_carry_the_level_but_not_the_reason(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "webhook_url", "http://receiver.test/hook")
    tid = new_ticket(client, people["user_h"])
    client.post(
        f"/tickets/{tid}/escalate",
        json={"reason": "Confidential reason"},
        headers=people["agent_h"],
    )
    [event] = outbox(db, "webhook", "ticket.escalated")
    assert event.payload["ticket"]["escalation_level"] == 1
    assert event.payload["changes"] == {"escalation_level": {"from": 0, "to": 1}}
    assert "Confidential reason" not in json.dumps(event.payload)


def test_escalation_rules(client, people):
    tid = new_ticket(client, people["user_h"])
    url = f"/tickets/{tid}/escalate"
    assert client.post(url, json={"reason": "Needs attention"}).status_code == 401
    assert (
        client.post(url, json={"reason": "Needs attention"}, headers=people["user_h"]).status_code
        == 403
    )
    assert client.post(url, json={"reason": "no"}, headers=people["agent_h"]).status_code == 422
    assert client.post(url, json={}, headers=people["agent_h"]).status_code == 422
    assert (
        client.post(
            "/tickets/99999/escalate", json={"reason": "Needs attention"}, headers=people["agent_h"]
        ).status_code
        == 404
    )
    client.patch(
        f"/tickets/{tid}",
        json={"status": "resolved", "resolution_code": "solution_provided"},
        headers=people["agent_h"],
    )
    assert (
        client.post(url, json={"reason": "Needs attention"}, headers=people["agent_h"]).status_code
        == 409
    )


def test_the_level_cannot_be_set_through_a_normal_update(client, people):
    tid = new_ticket(client, people["user_h"])
    response = client.patch(
        f"/tickets/{tid}",
        json={"escalation_level": 2, "priority": "high"},
        headers=people["agent_h"],
    )
    assert response.status_code == 200
    assert response.json()["escalation_level"] == 0
    assert response.json()["priority"] == "high"


# --- the email templates ------------------------------------------------------------------------


def template_payload(event_type, to, **extra):
    return {
        "event_id": "e1",
        "event_type": event_type,
        "occurred_at": "2026-12-17T00:00:00+00:00",
        "ticket": {
            "id": 7,
            "number": "INC0000007",
            "title": "VPN down",
            "status": "open",
            "priority": "high",
            "requester_name": "Alex Example",
            "requester_email": "alex@example.com",
            "assignee_name": None,
        },
        "changes": {},
        "to": to,
        **extra,
    }


def test_reply_and_comment_templates():
    reply = email_service.build_message(
        template_payload(
            "ticket.commented",
            "alex@example.com",
            comment={"author_name": "Sam Agent", "author_role": "agent", "body": "Try restarting"},
        )
    )
    assert reply["Subject"] == "[Helpdesk] INC0000007: new reply from support"
    assert "Hi Alex," in reply.get_content()
    assert "Try restarting" in reply.get_content()
    note = email_service.build_message(
        template_payload(
            "ticket.commented",
            "agents@example.com",
            comment={"author_name": "Alex Example", "author_role": "user", "body": "Still broken"},
        )
    )
    assert note["Subject"] == "[Helpdesk] INC0000007: new comment from Alex Example"
    assert "Still broken" in note.get_content()


def test_author_names_cannot_inject_headers():
    message = email_service.build_message(
        template_payload(
            "ticket.commented",
            "agents@example.com",
            comment={
                "author_name": "Sam\r\nBcc: evil@example.com",
                "author_role": "user",
                "body": "x",
            },
        )
    )
    assert "\n" not in message["Subject"]
    assert message["Bcc"] is None


def test_self_resolved_and_escalated_templates():
    with_note = email_service.build_message(
        template_payload("ticket.self_resolved", "agents@example.com", note="It was the cable")
    )
    assert "resolved by the requester" in with_note["Subject"]
    assert "It was the cable" in with_note.get_content()
    without = email_service.build_message(
        template_payload("ticket.self_resolved", "agents@example.com")
    )
    assert "Their note" not in without.get_content()
    escalated = email_service.build_message(
        template_payload(
            "ticket.escalated",
            "manager@example.com",
            escalation={"level": 2, "reason": "Executive affected"},
        )
    )
    assert escalated["Subject"] == "[ESCALATION L2] INC0000007: VPN down"
    assert "Executive affected" in escalated.get_content()
    assert "level 2" in escalated.get_content()


def test_a_malformed_escalation_email_is_rejected():
    with pytest.raises(ValueError):
        email_service.build_message(
            template_payload("ticket.escalated", "x@example.com", escalation={"level": "high"})
        )
