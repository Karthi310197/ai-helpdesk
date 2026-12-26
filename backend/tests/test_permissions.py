from app.models import Ticket


def test_agent_cannot_use_admin_reports(client, make_user, auth_headers):
    make_user("agent@example.com", role="agent")
    headers = auth_headers("agent@example.com")

    assert client.get("/reports/tickets.xlsx", headers=headers).status_code == 403
    assert client.get("/analytics/knowledge-gaps", headers=headers).status_code == 403


def test_dashboard_is_scoped_to_the_agent(client, db, make_user, auth_headers):
    agent = make_user("agent@example.com", role="agent")
    other = make_user("other@example.com", role="agent")
    make_user("admin@example.com", role="admin")
    requester = make_user("user@example.com")
    for assignee in (agent.id, other.id, None):
        db.add(Ticket(title="t", description="d", requester_id=requester.id, assignee_id=assignee))
    db.commit()

    mine = client.get("/analytics/summary", headers=auth_headers("agent@example.com")).json()
    assert mine["scope"] == "mine"
    assert mine["totals"]["created"] == 1
    assert mine["totals"]["open_now"] == 1
    assert sum(mine["by_status_now"].values()) == 1
    assert mine["self_service"] is None
    assert mine["records"] is None
    assert mine["articles"] == []

    everything = client.get("/analytics/summary", headers=auth_headers("admin@example.com")).json()
    assert everything["scope"] == "all"
    assert everything["totals"]["created"] == 3
