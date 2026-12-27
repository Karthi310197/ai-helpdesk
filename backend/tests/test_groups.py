"""Assignment groups: teams with their own ticket queue."""

import pytest


@pytest.fixture()
def people(make_user, auth_headers):
    users = {
        "user": make_user("user@example.com"),
        "agent": make_user("agent@example.com", role="agent"),
        "admin": make_user("admin@example.com", role="admin"),
    }
    headers = {role: auth_headers(u.email) for role, u in users.items()}
    return users, headers


def make_group(client, headers, name="Network", member_ids=()):
    body = {"name": name, "member_ids": list(member_ids)}
    return client.post("/groups", json=body, headers=headers)


def new_ticket(client, headers):
    body = {"title": "Wifi down", "description": "No wifi on level 2"}
    return client.post("/tickets", json=body, headers=headers).json()


def test_only_admin_manages_groups(client, people):
    _, headers = people
    assert make_group(client, headers["agent"]).status_code == 403
    assert client.get("/groups", headers=headers["user"]).status_code == 403
    group = make_group(client, headers["admin"]).json()
    assert client.get("/groups", headers=headers["agent"]).status_code == 200
    assert client.delete(f"/groups/{group['id']}", headers=headers["agent"]).status_code == 403


def test_names_are_unique_and_members_must_be_staff(client, people):
    users, headers = people
    admin = headers["admin"]
    assert make_group(client, admin).status_code == 201
    assert make_group(client, admin, "network").status_code == 409
    assert make_group(client, admin, "Desktop", [users["user"].id]).status_code == 422
    assert make_group(client, admin, "Desktop", [999]).status_code == 422
    assert [g["name"] for g in client.get("/groups", headers=admin).json()] == ["Network"]


def test_group_queue(client, people):
    users, headers = people
    group = make_group(client, headers["admin"], member_ids=[users["agent"].id]).json()
    ticket = new_ticket(client, headers["user"])
    new_ticket(client, headers["user"])  # stays outside the group

    def queue(role, **params):
        page = client.get("/tickets", params=params, headers=headers[role]).json()
        return [t["id"] for t in page["items"]]

    assert queue("agent", view="my_groups") == []
    updated = client.patch(
        f"/tickets/{ticket['id']}", json={"group_id": group["id"]}, headers=headers["agent"]
    )
    assert updated.json()["group"] == {"id": group["id"], "name": "Network"}
    assert queue("agent", view="my_groups") == [ticket["id"]]
    assert queue("admin", view="my_groups") == []  # not a member
    assert queue("admin", group_id=group["id"]) == [ticket["id"]]

    assert client.delete(f"/groups/{group['id']}", headers=headers["admin"]).status_code == 200
    assert client.get(f"/tickets/{ticket['id']}", headers=headers["agent"]).json()["group"] is None


def test_unknown_group_is_refused(client, people):
    _, headers = people
    ticket = new_ticket(client, headers["user"])
    response = client.patch(
        f"/tickets/{ticket['id']}", json={"group_id": 999}, headers=headers["agent"]
    )
    assert response.status_code == 422


def test_demoted_agent_leaves_the_group(client, people):
    users, headers = people
    make_group(client, headers["admin"], member_ids=[users["agent"].id])
    client.patch(f"/users/{users['agent'].id}", json={"role": "user"}, headers=headers["admin"])
    assert client.get("/groups", headers=headers["admin"]).json()[0]["members"] == []
