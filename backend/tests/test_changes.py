import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models import OutboxEvent
from app.services import email_service

START = "2027-01-09T09:00:00+00:00"
END = "2027-01-09T11:00:00+00:00"


@pytest.fixture()
def people(make_user, auth_headers):
    for email, role in [
        ("user@example.com", "user"),
        ("agent@example.com", "agent"),
        ("admin@example.com", "admin"),
        ("admin2@example.com", "admin"),
    ]:
        make_user(email, role=role)
    return {
        name: auth_headers(f"{name}@example.com") for name in ("user", "agent", "admin", "admin2")
    }


def create(client, headers, **extra):
    body = {
        "title": "Replace VPN certificate",
        "reason": "It expires",
        "implementation_plan": "Install the new one",
        "rollback_plan": "Restore the old one",
        "planned_start": START,
        "planned_end": END,
        **extra,
    }
    return client.post("/changes", json=body, headers=headers)


def move(client, headers, change_id, to, note=None):
    return client.post(
        f"/changes/{change_id}/transition", json={"to": to, "note": note}, headers=headers
    )


def test_changes_are_staff_only(client, people):
    assert client.get("/changes").status_code == 401
    assert client.get("/changes", headers=people["user"]).status_code == 403
    assert create(client, people["user"]).status_code == 403


def test_create_and_validation(client, people):
    agent = people["agent"]
    body = create(client, agent).json()
    assert (body["number"], body["status"]) == ("CHG0000001", "draft")
    assert create(client, agent, change_type="standard", risk="medium").status_code == 422
    assert create(client, agent, planned_end=START).status_code == 422
    assert create(client, agent, planned_start="2027-01-09T09:00:00").status_code == 422
    assert create(client, agent, problem_number="PRB9999999").status_code == 404
    assert client.get("/changes", headers=agent).json()["total"] == 1


def test_submitting_needs_a_rollback_plan(client, people):
    change_id = create(client, people["agent"], rollback_plan="").json()["id"]
    response = move(client, people["agent"], change_id, "submitted")
    assert response.status_code == 422
    assert "rollback plan" in response.json()["detail"]


def test_full_normal_flow(client, people):
    agent, admin = people["agent"], people["admin"]
    change_id = create(client, agent).json()["id"]
    submitted = move(client, agent, change_id, "submitted").json()
    assert "approved" not in submitted["allowed_transitions"]
    assert move(client, agent, change_id, "approved").status_code == 403
    approved = move(client, admin, change_id, "approved").json()
    assert approved["approved_by"]["email"] == "admin@example.com"
    for status in ("scheduled", "implementing", "implemented"):
        assert move(client, agent, change_id, status).status_code == 200
    assert move(client, agent, change_id, "closed").status_code == 422
    closed = move(client, agent, change_id, "closed", "Worked first time").json()
    assert [h["to_status"] for h in closed["history"]] == [
        "draft",
        "submitted",
        "approved",
        "scheduled",
        "implementing",
        "implemented",
        "closed",
    ]


def test_nobody_decides_on_their_own_change(client, people):
    own = create(client, people["admin"]).json()["id"]
    move(client, people["admin"], own, "submitted")
    assert move(client, people["admin"], own, "approved").status_code == 403
    assert move(client, people["admin2"], own, "approved").status_code == 200

    submitted_by_admin = create(client, people["agent"]).json()["id"]
    move(client, people["admin"], submitted_by_admin, "submitted")
    assert move(client, people["admin"], submitted_by_admin, "approved").status_code == 403


def test_standard_changes_are_approved_automatically(client, people):
    change_id = create(client, people["agent"], change_type="standard", risk="low").json()["id"]
    body = move(client, people["agent"], change_id, "submitted").json()
    assert body["status"] == "approved"
    assert body["approved_by"] is None


def test_only_drafts_can_be_edited(client, people):
    agent = people["agent"]
    change_id = create(client, agent).json()["id"]
    move(client, agent, change_id, "submitted")
    url = f"/changes/{change_id}"
    assert client.patch(url, json={"rollback_plan": "new"}, headers=agent).status_code == 409
    me = client.get("/auth/me", headers=agent).json()["id"]
    assert client.patch(url, json={"assignee_id": me}, headers=agent).status_code == 200


def test_rejection_and_rework(client, people):
    agent, admin = people["agent"], people["admin"]
    change_id = create(client, agent).json()["id"]
    move(client, agent, change_id, "submitted")
    assert move(client, admin, change_id, "rejected").status_code == 422
    assert move(client, admin, change_id, "rejected", "No test plan").status_code == 200
    assert move(client, agent, change_id, "draft").json()["status"] == "draft"
    assert move(client, agent, change_id, "implemented").status_code == 409


def test_overlapping_windows_warn(client, people):
    agent = people["agent"]
    first = create(client, agent).json()
    move(client, agent, first["id"], "submitted")
    second = create(client, agent).json()
    assert second["overlaps"] == [first["number"]]
    later = create(
        client,
        agent,
        planned_start="2027-02-01T09:00:00+00:00",
        planned_end="2027-02-01T10:00:00+00:00",
    ).json()
    assert later["overlaps"] == []


def test_linking_a_problem(client, people):
    problem = client.post(
        "/problems", json={"title": "Cert expiry", "description": "d"}, headers=people["agent"]
    ).json()
    change = create(client, people["agent"], problem_number=problem["number"].lower()).json()
    assert change["problem"]["number"] == problem["number"]


def test_approval_emails(client, db, people, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    agent, admin = people["agent"], people["admin"]
    change_id = create(client, agent, change_type="emergency").json()["id"]
    move(client, agent, change_id, "submitted")
    move(client, admin, change_id, "approved")
    db.expire_all()
    rows = list(db.scalars(select(OutboxEvent).order_by(OutboxEvent.id)))
    assert sorted(r.payload["to"] for r in rows[:2]) == ["admin2@example.com", "admin@example.com"]
    assert (rows[2].event_type, rows[2].payload["to"]) == ("change.approved", "agent@example.com")
    message = email_service.build_message(rows[0].payload)
    assert message["Subject"].startswith("[EMERGENCY] CHG0000001 approval needed")


def test_dashboard_counts(client, people):
    agent = people["agent"]
    change_id = create(client, agent).json()["id"]
    move(client, agent, change_id, "submitted")
    client.post("/problems", json={"title": "Open one", "description": "d"}, headers=agent)
    records = client.get("/analytics/summary", headers=people["admin"]).json()["records"]
    assert (records["awaiting_approval"], records["open_problems"]) == (1, 1)
