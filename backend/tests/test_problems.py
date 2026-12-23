import pytest


@pytest.fixture()
def people(make_user, auth_headers):
    make_user("user@example.com")
    make_user("agent@example.com", role="agent")
    return {
        "user": auth_headers("user@example.com"),
        "agent": auth_headers("agent@example.com"),
    }


def new_ticket(client, headers, **extra):
    body = {"title": "VPN fails", "description": "Cannot connect", **extra}
    response = client.post("/tickets", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def new_problem(client, headers, **extra):
    body = {"title": "VPN certificate", "description": "Many VPN failures", **extra}
    return client.post("/problems", json=body, headers=headers)


def patch(client, headers, problem_id, **changes):
    return client.patch(f"/problems/{problem_id}", json=changes, headers=headers)


def test_problems_are_staff_only(client, people):
    assert client.get("/problems").status_code == 401
    assert client.get("/problems", headers=people["user"]).status_code == 403
    assert new_problem(client, people["user"]).status_code == 403


def test_numbering_and_creating_from_an_incident(client, people):
    incident = new_ticket(client, people["user"])
    first = new_problem(client, people["agent"], incident_number=incident["number"].lower())
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["number"] == "PRB0000001"
    assert body["incident_count"] == 1
    assert body["allowed_transitions"] == ["investigating", "known_error"]
    assert new_problem(client, people["agent"]).json()["number"] == "PRB0000002"


def test_a_bad_incident_number_creates_nothing(client, people):
    assert new_problem(client, people["agent"], incident_number="INC9999999").status_code == 404
    assert client.get("/problems", headers=people["agent"]).json()["total"] == 0


def test_linking_rules(client, people):
    agent = people["agent"]
    incident = new_ticket(client, people["user"])
    request = new_ticket(client, people["user"], ticket_type="request")
    first = new_problem(client, agent).json()["id"]
    second = new_problem(client, agent).json()["id"]

    def link(problem_id, number):
        return client.post(
            f"/problems/{problem_id}/incidents", json={"number": number}, headers=agent
        )

    assert link(first, request["number"]).status_code == 422
    assert link(first, incident["number"]).status_code == 200
    assert link(first, incident["number"]).status_code == 200  # repeating is harmless
    assert link(second, incident["number"]).status_code == 409
    unlink = f"/problems/{first}/incidents/{incident['id']}"
    assert client.delete(unlink, headers=agent).json()["incidents"] == []
    assert client.delete(unlink, headers=agent).status_code == 404
    assert link(second, incident["number"]).status_code == 200


def test_workflow(client, people):
    agent = people["agent"]
    pid = new_problem(client, agent).json()["id"]
    assert patch(client, agent, pid, status="closed").status_code == 409
    assert patch(client, agent, pid, status="known_error").status_code == 422
    known = patch(client, agent, pid, status="known_error", root_cause="Certificate expired")
    assert known.status_code == 200
    assert patch(client, agent, pid, root_cause="").status_code == 422
    resolved = patch(client, agent, pid, status="resolved").json()
    assert resolved["resolved_at"] is not None
    closed = patch(client, agent, pid, status="closed").json()
    assert [h["to_status"] for h in closed["history"]] == [
        "new",
        "known_error",
        "resolved",
        "closed",
    ]
    assert patch(client, agent, pid, title="Changed").status_code == 409


def test_workaround_is_visible_to_staff_only(client, people):
    incident = new_ticket(client, people["user"])
    pid = new_problem(client, people["agent"], incident_number=incident["number"]).json()["id"]
    patch(client, people["agent"], pid, workaround="Use the web portal")
    url = f"/problems/for-ticket/{incident['id']}"
    assert client.get(url, headers=people["agent"]).json()["workaround"] == "Use the web portal"
    assert client.get(url, headers=people["user"]).status_code == 403
    own = client.get(f"/tickets/{incident['id']}", headers=people["user"]).text
    assert "Use the web portal" not in own


def test_an_unlinked_ticket_has_no_problem(client, people):
    ticket = new_ticket(client, people["user"])
    response = client.get(f"/problems/for-ticket/{ticket['id']}", headers=people["agent"])
    assert response.status_code == 200
    assert response.json() is None
