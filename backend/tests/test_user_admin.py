"""Admin user management: create, change role, disable and reset passwords."""


def make_admin(make_user, auth_headers):
    make_user("admin@example.com", role="admin")
    return auth_headers("admin@example.com")


def new_account(client, headers, **overrides):
    body = {"name": "New Person", "email": "new@example.com", "password": "Password123!"}
    return client.post("/users", json=body | overrides, headers=headers)


def test_only_admin_can_manage_users(client, make_user, auth_headers):
    target = make_user("u@example.com")
    make_user("agent@example.com", role="agent")
    for email in ("u@example.com", "agent@example.com"):
        headers = auth_headers(email)
        assert client.get("/users/accounts", headers=headers).status_code == 403
        assert new_account(client, headers).status_code == 403
        response = client.patch(f"/users/{target.id}", json={"role": "admin"}, headers=headers)
        assert response.status_code == 403


def test_admin_creates_an_agent_who_can_log_in(client, make_user, auth_headers):
    headers = make_admin(make_user, auth_headers)
    response = new_account(client, headers, role="agent", email="NEW@example.com")
    assert response.status_code == 201
    assert response.json()["role"] == "agent"
    assert "password" not in response.text
    assert auth_headers("new@example.com")
    assert new_account(client, headers).status_code == 409


def test_role_must_be_a_real_role(client, make_user, auth_headers):
    headers = make_admin(make_user, auth_headers)
    assert new_account(client, headers, role="system").status_code == 422


def test_disabled_account_is_shut_out_at_once(client, make_user, auth_headers):
    headers = make_admin(make_user, auth_headers)
    agent = make_user("agent@example.com", role="agent")
    agent_headers = auth_headers("agent@example.com")

    response = client.patch(f"/users/{agent.id}", json={"is_active": False}, headers=headers)
    assert response.status_code == 200
    assert client.get("/auth/me", headers=agent_headers).status_code == 401
    login = client.post(
        "/auth/login", data={"username": "agent@example.com", "password": "Password123!"}
    )
    assert login.status_code == 401
    # No longer offered as an assignee or caller, but still visible to the admin
    assert agent.id not in [u["id"] for u in client.get("/users", headers=headers).json()]
    assert agent.id in [u["id"] for u in client.get("/users/accounts", headers=headers).json()]

    client.patch(f"/users/{agent.id}", json={"is_active": True}, headers=headers)
    assert auth_headers("agent@example.com")


def test_disabling_an_agent_returns_open_tickets_to_the_queue(client, make_user, auth_headers):
    headers = make_admin(make_user, auth_headers)
    agent = make_user("agent@example.com", role="agent")
    make_user("u@example.com")
    ticket = client.post(
        "/tickets",
        json={"title": "Printer broken", "description": "It will not print anything"},
        headers=auth_headers("u@example.com"),
    ).json()
    client.patch(f"/tickets/{ticket['id']}", json={"assignee_id": agent.id}, headers=headers)

    response = client.patch(f"/users/{agent.id}", json={"is_active": False}, headers=headers)
    assert response.json()["unassigned_tickets"] == 1
    assert client.get(f"/tickets/{ticket['id']}", headers=headers).json()["assignee"] is None
    refused = client.patch(
        f"/tickets/{ticket['id']}", json={"assignee_id": agent.id}, headers=headers
    )
    assert refused.status_code == 400


def test_password_reset_signs_out_old_sessions(client, make_user, auth_headers):
    headers = make_admin(make_user, auth_headers)
    person = make_user("u@example.com")
    old = auth_headers("u@example.com")

    response = client.patch(
        f"/users/{person.id}", json={"password": "BrandNew456!"}, headers=headers
    )
    assert response.status_code == 200
    assert client.get("/auth/me", headers=old).status_code == 401
    assert auth_headers("u@example.com", "BrandNew456!")


def test_admin_cannot_lock_themselves_out(client, make_user, auth_headers):
    admin = make_user("admin@example.com", role="admin")
    headers = auth_headers("admin@example.com")
    for body in ({"is_active": False}, {"role": "user"}):
        assert client.patch(f"/users/{admin.id}", json=body, headers=headers).status_code == 409
    renamed = client.patch(f"/users/{admin.id}", json={"name": "Boss"}, headers=headers)
    assert renamed.status_code == 200


def test_system_account_cannot_be_changed(client, make_user, auth_headers):
    headers = make_admin(make_user, auth_headers)
    system = make_user("robot@example.com", role="system")
    response = client.patch(f"/users/{system.id}", json={"role": "admin"}, headers=headers)
    assert response.status_code == 404
