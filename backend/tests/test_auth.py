def test_register_success(client):
    response = client.post(
        "/auth/register",
        json={"name": "New User", "email": "new@example.com", "password": "Password123!"},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "new@example.com"
    assert body["role"] == "user"
    assert "password" not in body
    assert "password_hash" not in body


def test_register_duplicate_email(client, make_user):
    make_user("taken@example.com")
    response = client.post(
        "/auth/register",
        json={"name": "Other", "email": "taken@example.com", "password": "Password123!"},
    )
    assert response.status_code == 409


def test_register_cannot_choose_role(client):
    response = client.post(
        "/auth/register",
        json={
            "name": "Sneaky",
            "email": "sneaky@example.com",
            "password": "Password123!",
            "role": "admin",
        },
    )
    assert response.status_code == 201
    assert response.json()["role"] == "user"


def test_register_short_password_rejected(client):
    response = client.post(
        "/auth/register",
        json={"name": "Short", "email": "short@example.com", "password": "abc"},
    )
    assert response.status_code == 422


def test_login_success(client, make_user):
    make_user("login@example.com")
    response = client.post(
        "/auth/login", data={"username": "login@example.com", "password": "Password123!"}
    )
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]


def test_login_wrong_password(client, make_user):
    make_user("login@example.com")
    response = client.post(
        "/auth/login", data={"username": "login@example.com", "password": "WrongPass1!"}
    )
    assert response.status_code == 401


def test_login_unknown_email(client):
    response = client.post(
        "/auth/login", data={"username": "nobody@example.com", "password": "Password123!"}
    )
    assert response.status_code == 401


def test_me_requires_token(client):
    assert client.get("/auth/me").status_code == 401


def test_me_rejects_garbage_token(client):
    response = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


def test_me_with_valid_token(client, make_user, auth_headers):
    make_user("me@example.com")
    response = client.get("/auth/me", headers=auth_headers("me@example.com"))
    assert response.status_code == 200
    assert response.json()["email"] == "me@example.com"


def test_users_list_forbidden_for_regular_user(client, make_user, auth_headers):
    make_user("user@example.com", role="user")
    response = client.get("/users", headers=auth_headers("user@example.com"))
    assert response.status_code == 403


def test_users_list_allowed_for_agent(client, make_user, auth_headers):
    make_user("agent@example.com", role="agent")
    response = client.get("/users", headers=auth_headers("agent@example.com"))
    assert response.status_code == 200
    assert len(response.json()) == 1
