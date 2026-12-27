from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.business_calendar import BusinessCalendar
from app.core.config import settings
from app.models import Comment, OutboxEvent, Ticket, User
from app.services import sla_service

UTC = timezone.utc
EVENTS = (
    "ticket.created,ticket.updated,ticket.resolved,ticket.urgent,ticket.commented,"
    "ticket.self_resolved,ticket.escalated,ticket.sla_warning,ticket.sla_breached"
)


@pytest.fixture(autouse=True)
def sla_settings(monkeypatch):
    monkeypatch.setattr(settings, "business_timezone", "UTC")
    monkeypatch.setattr(settings, "business_start", "09:00")
    monkeypatch.setattr(settings, "business_end", "17:00")
    monkeypatch.setattr(settings, "business_days", "mon,tue,wed,thu,fri")
    monkeypatch.setattr(settings, "sla_business_days", 2)
    monkeypatch.setattr(settings, "sla_warn_fraction", 0.25)
    monkeypatch.setattr(settings, "sla_auto_escalate", True)
    monkeypatch.setattr(settings, "outbox_events", EVENTS)
    monkeypatch.setattr(settings, "webhook_url", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "staff_notify_email", "agents@example.com")
    monkeypatch.setattr(settings, "escalation_level1_email", "lead@example.com")
    monkeypatch.setattr(settings, "escalation_level2_email", "manager@example.com")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """December 2026 in UTC. The 21st is a Monday."""
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


@pytest.fixture()
def calendar():
    return BusinessCalendar.from_settings(settings)


def fake_ticket(**values):
    base = {
        "status": "new",
        "priority": "medium",
        "sla_due_at": None,
        "sla_paused_at": None,
        "sla_target_minutes": None,
        "resolved_at": None,
    }
    return SimpleNamespace(**{**base, **values})


# --- the clock itself --------------------------------------------------------------


def test_start_sla_sets_target_and_due(calendar):
    ticket = fake_ticket()
    sla_service.start_sla(ticket, calendar, at(21, 9))
    assert ticket.sla_target_minutes == 960
    assert ticket.sla_due_at == at(22, 17)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (at(21, 10), "on_track"),
        (at(22, 14), "at_risk"),
        (at(22, 17), "at_risk"),
        (at(22, 17, 1), "breached"),
    ],
)
def test_running_states(calendar, now, expected):
    ticket = fake_ticket(status="open", sla_due_at=at(22, 17), sla_target_minutes=960)
    assert sla_service.sla_state(ticket, calendar, now) == expected


def test_other_states(calendar):
    now = at(22, 18)
    assert sla_service.sla_state(fake_ticket(), calendar, now) == "none"
    paused = fake_ticket(status="pending", sla_due_at=at(22, 17), sla_paused_at=at(22, 10))
    assert sla_service.sla_state(paused, calendar, now) == "paused"
    legacy_pending = fake_ticket(status="pending", sla_due_at=at(22, 17))
    assert sla_service.sla_state(legacy_pending, calendar, now) == "paused"
    met = fake_ticket(status="resolved", sla_due_at=at(22, 17), resolved_at=at(22, 16))
    assert sla_service.sla_state(met, calendar, now) == "met"
    missed = fake_ticket(status="closed", sla_due_at=at(22, 17), resolved_at=at(22, 18))
    assert sla_service.sla_state(missed, calendar, now) == "missed"


def test_pending_time_is_excluded(calendar):
    ticket = fake_ticket(status="open", sla_due_at=at(22, 17), sla_target_minutes=960)
    sla_service.apply_status_change(ticket, "open", "pending", calendar, at(21, 12))
    assert ticket.sla_paused_at == at(21, 12)
    sla_service.apply_status_change(ticket, "pending", "open", calendar, at(21, 15))
    assert ticket.sla_paused_at is None
    assert ticket.sla_due_at == at(23, 12)  # three business hours later


def test_pending_outside_business_hours_costs_nothing(calendar):
    ticket = fake_ticket(status="open", sla_due_at=at(22, 17), sla_target_minutes=960)
    sla_service.apply_status_change(ticket, "open", "pending", calendar, at(21, 18))
    sla_service.apply_status_change(ticket, "pending", "open", calendar, at(22, 8))
    assert ticket.sla_due_at == at(22, 17)


def test_resolving_from_pending_applies_the_pause(calendar):
    ticket = fake_ticket(status="open", sla_due_at=at(22, 17), sla_target_minutes=960)
    sla_service.apply_status_change(ticket, "open", "pending", calendar, at(21, 12))
    sla_service.apply_status_change(ticket, "pending", "resolved", calendar, at(21, 15))
    assert ticket.sla_due_at == at(23, 12)
    assert ticket.sla_paused_at is None


def test_time_spent_resolved_does_not_count_after_a_reopen(calendar):
    ticket = fake_ticket(status="resolved", sla_due_at=at(22, 17), sla_target_minutes=960)
    sla_service.apply_status_change(
        ticket, "resolved", "closed", calendar, at(23, 10), previous_resolved_at=at(22, 10)
    )
    assert ticket.sla_due_at == at(22, 17)  # resolved to closed changes nothing
    sla_service.apply_status_change(
        ticket, "closed", "open", calendar, at(23, 10), previous_resolved_at=at(22, 10)
    )
    assert ticket.sla_due_at == at(23, 17)  # Tuesday 10:00 to Wednesday 10:00 is 8 business hours


def test_rebuilding_from_history_matches_the_live_clock(calendar):
    steps = [
        ("new", "open", at(21, 10)),
        ("open", "pending", at(21, 12)),
        ("pending", "open", at(21, 15)),
        ("open", "resolved", at(22, 10)),
        ("resolved", "open", at(23, 10)),
        ("open", "pending", at(23, 12)),
    ]
    created = at(21, 9)
    live = fake_ticket(status="new")
    sla_service.start_sla(live, calendar, created)
    for old, new, when in steps:
        previous_resolved_at = live.resolved_at
        live.resolved_at = (live.resolved_at or when) if new in ("resolved", "closed") else None
        live.status = new
        sla_service.apply_status_change(live, old, new, calendar, when, previous_resolved_at)
    due, paused_since = sla_service.rebuild_due(created, live.sla_target_minutes, steps, calendar)
    assert due == live.sla_due_at
    assert paused_since == live.sla_paused_at == at(23, 12)


# --- through the API ---------------------------------------------------------------------


@pytest.fixture()
def people(make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    make_user("admin@example.com", role="admin")
    return {
        "user": auth_headers("user@example.com"),
        "agent": auth_headers("agent@example.com"),
        "admin": auth_headers("admin@example.com"),
    }


def new_ticket(client, headers, title="Printer jam"):
    response = client.post(
        "/tickets", json={"title": title, "description": "Paper stuck"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_new_tickets_start_the_clock(client, people):
    sla = new_ticket(client, people["user"])["sla"]
    assert sla["state"] == "on_track"
    assert sla["target_minutes"] == 960
    assert sla["business_timezone"] == "UTC"
    assert sla["due_at"] is not None
    assert sla["remaining_minutes"] > 240


def test_pending_pauses_and_resolving_finishes_the_clock(client, people):
    ticket_id = new_ticket(client, people["user"])["id"]
    url = f"/tickets/{ticket_id}"
    agent = people["agent"]
    assert (
        client.patch(url, json={"status": "pending"}, headers=agent).json()["sla"]["state"]
        == "paused"
    )
    assert (
        client.patch(url, json={"status": "open"}, headers=agent).json()["sla"]["state"]
        == "on_track"
    )
    done = client.patch(
        url,
        json={"status": "resolved", "resolution_code": "solution_provided"},
        headers=agent,
    ).json()
    assert done["sla"]["state"] == "met"
    reopened = client.patch(url, json={"status": "open"}, headers=agent).json()
    assert reopened["sla"]["state"] == "on_track"


def test_the_requester_and_staff_both_see_the_sla(client, people):
    ticket_id = new_ticket(client, people["user"])["id"]
    for who in ("user", "agent"):
        detail = client.get(f"/tickets/{ticket_id}", headers=people[who]).json()
        assert detail["sla"]["state"] == "on_track"


def test_tickets_without_a_clock_show_none(client, db, make_user, people):
    owner = make_user("owner@example.com")
    ticket = Ticket(title="Old ticket", description="d", requester_id=owner.id)
    db.add(ticket)
    db.commit()
    detail = client.get(f"/tickets/{ticket.id}", headers=people["agent"]).json()
    assert detail["sla"]["state"] == "none"
    assert detail["sla"]["due_at"] is None


def test_overdue_filter(client, db, people):
    late = new_ticket(client, people["user"], "Late")["id"]
    fine = new_ticket(client, people["user"], "Fine")["id"]
    done = new_ticket(client, people["user"], "Done")["id"]
    client.patch(
        f"/tickets/{done}",
        json={"status": "resolved", "resolution_code": "solution_provided"},
        headers=people["agent"],
    )
    past = datetime.now(UTC) - timedelta(days=3)
    for ticket_id in (late, done):
        db.get(Ticket, ticket_id).sla_due_at = past
    db.commit()
    result = client.get("/tickets?overdue=true", headers=people["agent"]).json()
    assert [t["id"] for t in result["items"]] == [late]
    assert result["items"][0]["sla"]["state"] == "breached"
    assert fine not in [t["id"] for t in result["items"]]


def test_calendar_and_holiday_endpoints(client, db, people):
    assert client.get("/sla/calendar").status_code == 401
    assert client.get("/sla/calendar", headers=people["user"]).status_code == 403
    info = client.get("/sla/calendar", headers=people["agent"]).json()
    assert (info["timezone"], info["target_minutes"], info["holidays"]) == ("UTC", 960, [])
    holiday = {"day": "2026-12-25", "name": "Christmas Day"}
    assert client.post("/sla/holidays", json=holiday, headers=people["agent"]).status_code == 403
    created = client.post("/sla/holidays", json=holiday, headers=people["admin"])
    assert created.status_code == 201
    assert client.post("/sla/holidays", json=holiday, headers=people["admin"]).status_code == 409
    bad_year = {"day": "1990-01-01", "name": "Too old"}
    assert client.post("/sla/holidays", json=bad_year, headers=people["admin"]).status_code == 422
    listed = client.get("/sla/calendar", headers=people["agent"]).json()["holidays"]
    assert [h["name"] for h in listed] == ["Christmas Day"]
    assert date(2026, 12, 25) in sla_service.load_calendar(db).holidays
    holiday_id = created.json()["id"]
    assert client.delete(f"/sla/holidays/{holiday_id}", headers=people["agent"]).status_code == 403
    assert client.delete(f"/sla/holidays/{holiday_id}", headers=people["admin"]).status_code == 200
    assert client.delete("/sla/holidays/9999", headers=people["admin"]).status_code == 404


# --- the monitor ----------------------------------------------------------------------------


def make_ticket(db, requester, due, **values):
    fields = {"status": "open", "sla_target_minutes": 960, "sla_due_at": due, **values}
    ticket = Ticket(title="VPN down", description="d", requester_id=requester.id, **fields)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


def emails(db, event_type):
    db.expire_all()
    rows = db.scalars(
        select(OutboxEvent).where(OutboxEvent.channel == "email").order_by(OutboxEvent.id)
    )
    return [r for r in rows if r.event_type == event_type]


def run(session_factory, now):
    return sla_service.run_sla_check(session_factory, now)


def test_a_warning_is_sent_once(db, make_user, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    ticket = make_ticket(db, make_user("user@example.com"), at(22, 17))
    now = at(22, 14)
    assert run(session_factory, now) == {"warned": 1, "breached": 0, "escalated": 0}
    assert run(session_factory, now) == {"warned": 0, "breached": 0, "escalated": 0}
    db.refresh(ticket)
    assert ticket.sla_warned_at is not None
    assert ticket.escalation_level == 0
    [mail] = emails(db, "ticket.sla_warning")
    assert mail.payload["to"] == "agents@example.com"
    assert mail.payload["sla"]["due"] == "Tue 22 Dec 17:00 UTC"


def test_a_ticket_with_plenty_of_time_is_left_alone(db, make_user, session_factory):
    ticket = make_ticket(db, make_user("user@example.com"), at(30, 17))
    assert run(session_factory, at(22, 10)) == {"warned": 0, "breached": 0, "escalated": 0}
    db.refresh(ticket)
    assert ticket.sla_warned_at is None


def test_a_breach_escalates_once(db, make_user, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    ticket = make_ticket(db, make_user("user@example.com"), at(22, 17))
    now = at(22, 17, 30)
    assert run(session_factory, now) == {"warned": 0, "breached": 1, "escalated": 1}
    assert run(session_factory, now) == {"warned": 0, "breached": 0, "escalated": 0}
    db.refresh(ticket)
    assert ticket.sla_breached_at is not None
    assert ticket.sla_warned_at is not None
    assert ticket.escalation_level == 1

    [note] = list(db.scalars(select(Comment).where(Comment.ticket_id == ticket.id)))
    assert note.is_internal
    assert note.body == "Escalated to level 1: SLA breached (due Tue 22 Dec 17:00 UTC)"
    assert note.author.name == "SLA Monitor"
    assert note.author.role == "system"

    [escalation] = emails(db, "ticket.escalated")
    assert escalation.payload["to"] == "lead@example.com"
    [breach] = emails(db, "ticket.sla_breached")
    assert breach.payload["to"] == "agents@example.com"
    assert breach.payload["sla"]["escalated_to_level"] == 1


def test_breaches_stop_escalating_at_the_top_level(db, make_user, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    ticket = make_ticket(db, make_user("user@example.com"), at(22, 17), escalation_level=2)
    assert run(session_factory, at(22, 18)) == {"warned": 0, "breached": 1, "escalated": 0}
    db.refresh(ticket)
    assert ticket.escalation_level == 2
    assert emails(db, "ticket.escalated") == []
    [breach] = emails(db, "ticket.sla_breached")
    assert breach.payload["sla"]["escalated_to_level"] is None


def test_auto_escalation_can_be_switched_off(db, make_user, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "sla_auto_escalate", False)
    ticket = make_ticket(db, make_user("user@example.com"), at(22, 17))
    assert run(session_factory, at(22, 18)) == {"warned": 0, "breached": 1, "escalated": 0}
    db.refresh(ticket)
    assert ticket.escalation_level == 0
    assert ticket.sla_breached_at is not None


def test_paused_closed_and_clockless_tickets_are_ignored(db, make_user, session_factory):
    user = make_user("user@example.com")
    make_ticket(db, user, at(22, 17), status="pending", sla_paused_at=at(21, 12))
    make_ticket(db, user, at(22, 17), status="resolved", resolved_at=at(21, 12))
    make_ticket(db, user, None)
    assert run(session_factory, at(22, 18)) == {"warned": 0, "breached": 0, "escalated": 0}


def test_one_bad_ticket_does_not_stop_the_others(db, make_user, session_factory, monkeypatch):
    user = make_user("user@example.com")
    first = make_ticket(db, user, at(22, 16))
    second = make_ticket(db, user, at(22, 17))
    real = sla_service._check_one

    def flaky(session, ticket_id, now):
        if ticket_id == first.id:
            raise RuntimeError("boom")
        return real(session, ticket_id, now)

    monkeypatch.setattr(sla_service, "_check_one", flaky)
    assert run(session_factory, at(22, 18)) == {"warned": 0, "breached": 1, "escalated": 1}
    db.refresh(first)
    db.refresh(second)
    assert first.sla_breached_at is None
    assert second.sla_breached_at is not None


def test_the_monitor_account_cannot_be_used(client, db, make_user, session_factory, people):
    make_ticket(db, make_user("owner@example.com"), at(22, 17))
    run(session_factory, at(22, 18))
    monitor = db.scalar(select(User).where(User.email == sla_service.SYSTEM_EMAIL))
    assert monitor is not None
    listed = [u["email"] for u in client.get("/users", headers=people["agent"]).json()]
    assert sla_service.SYSTEM_EMAIL not in listed
    login = client.post(
        "/auth/login", data={"username": sla_service.SYSTEM_EMAIL, "password": "anything"}
    )
    assert login.status_code == 401
    ticket_id = new_ticket(client, people["user"])["id"]
    assign = client.patch(
        f"/tickets/{ticket_id}", json={"assignee_id": monitor.id}, headers=people["agent"]
    )
    assert assign.status_code == 400


# --- the dashboard -----------------------------------------------------------------------------


def test_dashboard_sla_numbers(client, db, make_user, people):
    now = datetime.now(UTC)
    owner = make_user("owner@example.com")
    make_ticket(db, owner, now - timedelta(days=3))  # breached
    make_ticket(db, owner, now + timedelta(minutes=1))  # at risk
    make_ticket(db, owner, now + timedelta(days=30))  # on track
    make_ticket(db, owner, now + timedelta(days=1), status="pending", sla_paused_at=now)
    make_ticket(db, owner, now, status="resolved", resolved_at=now - timedelta(hours=1))  # met
    make_ticket(
        db, owner, now - timedelta(hours=2), status="closed", resolved_at=now - timedelta(hours=1)
    )  # missed
    body = client.get("/analytics/summary?days=7", headers=people["admin"]).json()["sla"]
    assert body["open"] == {"on_track": 1, "at_risk": 1, "breached": 1, "paused": 1}
    assert body["finished"] == {"met": 1, "missed": 1, "met_rate": 0.5}
    assert body["target_business_days"] == 2


# --- targets by priority -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("priority", "minutes"), [("urgent", 240), ("high", 480), ("medium", 960), ("low", 2400)]
)
def test_each_priority_has_its_own_target(calendar, priority, minutes):
    ticket = fake_ticket(priority=priority)
    sla_service.start_sla(ticket, calendar, at(21, 9))
    assert ticket.sla_target_minutes == minutes


def test_changing_priority_moves_the_due_time(client, people):
    before = new_ticket(client, people["user"])
    url = f"/tickets/{before['id']}"
    urgent = client.patch(url, json={"priority": "urgent"}, headers=people["agent"]).json()["sla"]
    assert urgent["target_minutes"] == 240
    assert urgent["due_at"] < before["sla"]["due_at"]
    low = client.patch(url, json={"priority": "low"}, headers=people["agent"]).json()["sla"]
    assert low["target_minutes"] == 2400
    assert low["due_at"] > before["sla"]["due_at"]


def test_priority_change_keeps_a_paused_clock_paused(client, people):
    url = f"/tickets/{new_ticket(client, people['user'])['id']}"
    sla = client.patch(
        url, json={"status": "pending", "priority": "high"}, headers=people["agent"]
    ).json()["sla"]
    assert (sla["state"], sla["target_minutes"]) == ("paused", 480)


def test_priority_change_leaves_a_finished_ticket_alone(client, people):
    url = f"/tickets/{new_ticket(client, people['user'])['id']}"
    done = {"status": "resolved", "resolution_code": "solution_provided"}
    client.patch(url, json=done, headers=people["agent"])
    sla = client.patch(url, json={"priority": "urgent"}, headers=people["agent"]).json()["sla"]
    assert sla["target_minutes"] == 960


def test_at_risk_queue_uses_each_tickets_own_target(client, people, db, calendar):
    urgent_id = new_ticket(client, people["user"], "Urgent one")["id"]
    low_id = new_ticket(client, people["user"], "Low one")["id"]
    # Both are due in 90 business minutes: late for a low ticket, plenty for an urgent one
    due = calendar.add_business_minutes(datetime.now(UTC), 90)
    for ticket_id, priority, minutes in ((urgent_id, "urgent", 240), (low_id, "low", 2400)):
        ticket = db.get(Ticket, ticket_id)
        ticket.priority, ticket.sla_target_minutes, ticket.sla_due_at = priority, minutes, due
    db.commit()
    page = client.get("/tickets", params={"view": "at_risk"}, headers=people["agent"]).json()
    assert [t["id"] for t in page["items"]] == [low_id]
