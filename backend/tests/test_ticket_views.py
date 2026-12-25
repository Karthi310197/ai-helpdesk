from datetime import datetime, timedelta, timezone

from app.models import Ticket


def _ticket(db, requester, **values):
    ticket = Ticket(title="Test ticket", description="Test", requester_id=requester.id, **values)
    db.add(ticket)
    db.commit()
    return ticket


def test_queue_tabs(client, db, make_user, auth_headers):
    agent = make_user("agent@example.com", role="agent")
    requester = make_user("user@example.com")
    now = datetime.now(timezone.utc)
    later = now + timedelta(days=30)

    mine = _ticket(db, requester, status="open", assignee_id=agent.id, sla_due_at=later)
    soon = _ticket(db, requester, status="open", sla_due_at=now + timedelta(minutes=1))
    late = _ticket(db, requester, status="open", sla_due_at=now - timedelta(days=1))
    waiting = _ticket(db, requester, status="pending", sla_due_at=now - timedelta(days=1))
    _ticket(db, requester, status="resolved", sla_due_at=now - timedelta(days=1))

    headers = auth_headers("agent@example.com")

    def ids(view):
        response = client.get(f"/tickets?view={view}", headers=headers)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    assert ids("open") == {mine.id, soon.id, late.id, waiting.id}
    assert ids("mine") == {mine.id}
    assert ids("unassigned") == {soon.id, late.id, waiting.id}
    assert ids("at_risk") == {soon.id}
    assert ids("breached") == {late.id}
