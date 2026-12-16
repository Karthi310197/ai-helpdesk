import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.api import auth as auth_api
from app.core import startup_checks
from app.core.config import settings
from app.main import app
from app.models import AILog, OutboxEvent
from scripts.purge_old_data import purge

PUBLIC = {("GET", "/health"), ("POST", "/auth/login"), ("POST", "/auth/register")}
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


@pytest.fixture(autouse=True)
def open_registration(monkeypatch):
    monkeypatch.setattr(settings, "allow_registration", True)


# --- nothing is accidentally public ---------------------------------------------------


def test_every_endpoint_requires_login(client):
    paths = app.openapi()["paths"]
    checked = 0
    for route_path, operations in paths.items():
        path = re.sub(r"\{[^}]+\}", "1", route_path)
        for method in operations:
            if method not in HTTP_METHODS:
                continue
            if (method.upper(), route_path) in PUBLIC:
                continue
            response = client.request(method.upper(), path)
            assert response.status_code in (401, 403), (
                f"{method.upper()} {route_path} answered {response.status_code} without a login"
            )
            checked += 1
    assert checked >= 10  # guards against the loop silently checking nothing


# --- sign-in ---------------------------------------------------------------------------


def test_login_is_rate_limited_per_email(client, make_user, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_per_minute", 3)
    make_user("victim@example.com")
    make_user("other@example.com")
    wrong = {"username": "victim@example.com", "password": "WrongPass1!"}
    assert [client.post("/auth/login", data=wrong).status_code for _ in range(4)] == [
        401,
        401,
        401,
        429,
    ]
    other = {"username": "other@example.com", "password": "WrongPass1!"}
    assert (
        client.post("/auth/login", data=other).status_code == 401
    )  # a different account is unaffected


def test_registration_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "register_rate_limit_per_minute", 2)
    codes = [
        client.post(
            "/auth/register",
            json={"name": "N", "email": f"n{i}@example.com", "password": "Password123!"},
        ).status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]


def test_unknown_email_still_spends_hashing_time(client, monkeypatch):
    calls = []
    monkeypatch.setattr(auth_api, "burn_password_time", lambda password: calls.append(password))
    response = client.post(
        "/auth/login", data={"username": "nobody@example.com", "password": "Password123!"}
    )
    assert response.status_code == 401
    assert calls == ["Password123!"]


def test_very_long_login_password_is_a_plain_401(client, make_user):
    make_user("long@example.com")
    response = client.post(
        "/auth/login", data={"username": "long@example.com", "password": "x" * 500}
    )
    assert response.status_code == 401


def test_password_limit_counts_bytes_not_characters(client):
    too_long = "é" * 40  # 40 characters but 80 bytes
    response = client.post(
        "/auth/register", json={"name": "N", "email": "a@example.com", "password": too_long}
    )
    assert response.status_code == 422
    exactly_72 = client.post(
        "/auth/register", json={"name": "N", "email": "b@example.com", "password": "a" * 72}
    )
    assert exactly_72.status_code == 201


# --- the API surface -----------------------------------------------------------------------


def test_security_headers_are_present(client):
    headers = client.get("/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert headers["cache-control"] == "no-store"


def test_oversized_requests_are_rejected(client):
    response = client.post(
        "/auth/login",
        content=b"x",
        headers={
            "content-length": "5000000",
            "content-type": "application/x-www-form-urlencoded",
        },
    )
    assert response.status_code == 413


# --- startup checks ----------------------------------------------------------------------------


def good_production(**changes):
    values = {
        "environment": "production",
        "jwt_secret": "a-long-random-secret-for-tests-0123456789",
        "database_url": "postgresql+psycopg2://app:s3cret@db:5432/app",
        "cors_origins": "https://helpdesk.example.com",
        "webhook_url": "",
    }
    values.update(changes)
    return settings.model_copy(update=values)


def test_good_production_settings_pass():
    assert startup_checks.production_problems(good_production()) == []
    startup_checks.enforce(good_production())  # must not raise


@pytest.mark.parametrize(
    "changes",
    [
        {"jwt_secret": "dev-only-change-me"},
        {"jwt_secret": "short"},
        {"database_url": "postgresql+psycopg2://helpdesk:helpdesk@db:5432/helpdesk"},
        {"cors_origins": "*"},
        {"webhook_url": "https://example.com/hook", "webhook_secret": "", "webhook_token": ""},
    ],
)
def test_unsafe_production_settings_are_refused(changes):
    config = good_production(**changes)
    assert startup_checks.production_problems(config)
    with pytest.raises(RuntimeError):
        startup_checks.enforce(config)


def test_development_only_warns(caplog):
    config = settings.model_copy(update={"environment": "development", "jwt_secret": "short"})
    startup_checks.enforce(config)  # must not raise
    assert "JWT_SECRET" in caplog.text


# --- retention ----------------------------------------------------------------------------------


def test_purge_removes_only_old_finished_data(db):
    old = datetime.now(timezone.utc) - timedelta(days=40)
    db.add_all(
        [
            AILog(task="triage", input="old", created_at=old),
            AILog(task="triage", input="new"),
            OutboxEvent(
                channel="webhook", event_type="e", payload={}, status="sent", created_at=old
            ),
            OutboxEvent(
                channel="webhook", event_type="e", payload={}, status="pending", created_at=old
            ),
            OutboxEvent(channel="webhook", event_type="e", payload={}, status="sent"),
        ]
    )
    db.commit()
    assert purge(db, 30, dry_run=True) == {"ai_logs": 1, "outbox_events": 1}
    assert db.scalar(select(func.count()).select_from(AILog)) == 2  # a dry run deletes nothing
    assert purge(db, 30) == {"ai_logs": 1, "outbox_events": 1}
    assert db.scalar(select(func.count()).select_from(AILog)) == 1
    assert db.scalar(select(func.count()).select_from(OutboxEvent)) == 2  # pending and recent kept
