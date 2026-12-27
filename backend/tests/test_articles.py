"""The knowledge base screen, and finding old tickets that look alike."""

import pytest

from scripts.seed_taxonomy import sync

ARTICLE = {
    "title": "Printer shows offline",
    "category": "hardware",
    "symptoms": "The office printer shows as offline and nothing prints",
    "steps": "1. Turn the printer off and on.\n2. Remove it and add it again.",
    "tags": ["Printer", " offline ", "printer"],
}


@pytest.fixture()
def people(db, make_user, auth_headers):
    categories = [{"slug": s, "name": s.title(), "children": []} for s in ("hardware", "email")]
    sync(db, {"departments": [], "categories": categories})
    db.commit()
    for email, role in (("user@x.com", "user"), ("agent@x.com", "agent"), ("admin@x.com", "admin")):
        make_user(email, role=role)
    return {role: auth_headers(f"{role}@x.com") for role in ("user", "agent", "admin")}


def create(client, headers, **overrides):
    return client.post("/articles", json=ARTICLE | overrides, headers=headers)


def ask(client, headers):
    body = {"message": "my office printer shows offline and nothing prints"}
    return client.post("/help/ask", json=body, headers=headers).json()


def test_users_cannot_open_the_knowledge_base_screen(client, people):
    assert client.get("/articles", headers=people["user"]).status_code == 403
    assert create(client, people["user"]).status_code == 403


def test_agent_writes_a_draft_and_admin_publishes_it(client, people):
    response = create(client, people["agent"])
    assert response.status_code == 201, response.text
    article = response.json()
    assert article["published"] is False
    assert article["tags"] == ["printer", "offline"]
    url = f"/articles/{article['id']}"

    # A draft is never shown to users
    assert ask(client, people["user"])["matched"] is False
    assert client.post(f"{url}/publish", headers=people["agent"]).status_code == 403

    assert client.post(f"{url}/publish", headers=people["admin"]).json()["published"] is True
    assert ask(client, people["user"])["articles"][0]["id"] == article["id"]

    # Once published, only an admin changes it
    assert client.put(url, json=ARTICLE, headers=people["agent"]).status_code == 403
    assert client.put(url, json=ARTICLE, headers=people["admin"]).status_code == 200
    assert client.delete(url, headers=people["agent"]).status_code == 403

    client.post(f"{url}/unpublish", headers=people["admin"])
    assert ask(client, people["user"])["matched"] is False
    feedback = {"article_id": article["id"], "helped": True}
    assert client.post("/help/feedback", json=feedback, headers=people["user"]).status_code == 404


def test_titles_are_unique_and_categories_real(client, people):
    assert create(client, people["agent"]).status_code == 201
    assert create(client, people["agent"], title="printer SHOWS offline").status_code == 409
    assert create(client, people["agent"], title="Another one", category="nope").status_code == 422


def test_search_and_filter(client, people):
    create(client, people["agent"])
    headers = people["agent"]
    assert len(client.get("/articles", params={"q": "printer"}, headers=headers).json()) == 1
    assert client.get("/articles", params={"q": "100%"}, headers=headers).json() == []
    assert client.get("/articles", params={"published": True}, headers=headers).json() == []


def new_ticket(client, headers, title, description="Please help"):
    body = {"title": title, "description": description}
    return client.post("/tickets", json=body, headers=headers).json()


def resolve(client, headers, ticket, note):
    changes = {
        "status": "resolved",
        "resolution_code": "solution_provided",
        "resolution_note": note,
    }
    client.patch(f"/tickets/{ticket['id']}", json=changes, headers=headers)


def test_similar_resolved_tickets(client, people):
    user, agent = people["user"], people["agent"]
    old = new_ticket(client, user, "Outlook keeps asking for a password")
    resolve(client, agent, old, "Removed the saved credential and signed in again")
    unrelated = new_ticket(client, user, "Monitor flickers")
    resolve(client, agent, unrelated, "Replaced the cable")
    new_ticket(client, user, "Outlook password prompt still open")  # not resolved
    current = new_ticket(client, user, "Outlook asks for password again")

    url = f"/tickets/{current['id']}/similar"
    found = client.get(url, headers=agent).json()
    assert [t["number"] for t in found] == [old["number"]]
    assert found[0]["resolution_note"].startswith("Removed")
    assert client.get(url, headers=user).status_code == 403


def test_similar_search_copes_with_odd_titles(client, people):
    ticket = new_ticket(client, people["user"], "the and & | ! :*")
    response = client.get(f"/tickets/{ticket['id']}/similar", headers=people["agent"])
    assert response.status_code == 200
    assert response.json() == []
