import pytest


@pytest.fixture()
def people(make_user, auth_headers):
    caller = make_user("user@example.com", name="Casey Caller")
    make_user("agent@example.com", role="agent")
    make_user("other@example.com", role="agent")
    make_user("admin@example.com", role="admin")
    return {
        "caller": caller,
        "user": auth_headers("user@example.com"),
        "agent": auth_headers("agent@example.com"),
        "other": auth_headers("other@example.com"),
        "admin": auth_headers("admin@example.com"),
    }


def log(client, people, who="agent", **values):
    body = {
        "channel": "phone",
        "caller_id": people["caller"].id,
        "subject": "Cannot print",
        "details": "Called about the printer",
        **values,
    }
    response = client.post("/interactions", json=body, headers=people[who])
    assert response.status_code == 201, response.text
    return response.json()


def test_normal_users_have_no_access(client, people):
    assert client.get("/interactions", headers=people["user"]).status_code == 403
    assert client.post("/interactions", json={}, headers=people["user"]).status_code == 403


def test_create_incident_for_the_caller(client, people):
    item = log(client, people)
    assert item["number"].startswith("INT")

    url = f"/interactions/{item['id']}/create-incident"
    response = client.post(url, headers=people["agent"])
    assert response.status_code == 200, response.text
    linked = response.json()
    assert linked["status"] == "linked"
    assert linked["ticket"]["number"].startswith("INC")

    ticket = client.get(f"/tickets/{linked['ticket']['id']}", headers=people["user"]).json()
    assert ticket["requester"]["id"] == people["caller"].id
    assert ticket["assignee"]["email"] == "agent@example.com"
    assert ticket["sla"]["state"] != "none"
    # A second click must not create a second ticket
    assert client.post(url, headers=people["agent"]).status_code == 409


def test_link_to_an_existing_incident(client, people):
    first = log(client, people)
    ticket = client.post(
        f"/interactions/{first['id']}/create-incident", headers=people["agent"]
    ).json()["ticket"]

    second = log(client, people, channel="email")
    url = f"/interactions/{second['id']}/link"
    missing = client.post(url, json={"ticket_number": "INC9999999"}, headers=people["agent"])
    assert missing.status_code == 404
    linked = client.post(
        url, json={"ticket_number": ticket["number"].lower()}, headers=people["agent"]
    )
    assert linked.json()["ticket"]["id"] == ticket["id"]

    on_ticket = client.get(f"/interactions?ticket_id={ticket['id']}", headers=people["other"])
    assert on_ticket.json()["total"] == 2


def test_agents_see_their_own_and_admin_sees_all(client, people):
    mine = log(client, people)
    log(client, people, who="other")

    assert client.get("/interactions", headers=people["agent"]).json()["total"] == 1
    assert client.get("/interactions", headers=people["admin"]).json()["total"] == 2
    url = f"/interactions/{mine['id']}/resolve"
    assert client.post(url, json={}, headers=people["other"]).status_code == 404
    done = client.post(url, json={"note": "Restarted the printer"}, headers=people["admin"])
    assert done.json()["status"] == "resolved"
