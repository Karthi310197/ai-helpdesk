import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401  (registers all tables)
from app.core.db import Base, get_db
from app.core.security import hash_password
from app.main import app
from app.models import User

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://helpdesk:helpdesk@localhost:5433/helpdesk_test",
)

engine = create_engine(TEST_DATABASE_URL)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


TEST_LOCK_ID = 727274  # any constant number


@pytest.fixture(scope="session")
def _tables():
    # One pytest run at a time: a second run waits here instead of wiping this run's data
    lock_conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    lock_conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": TEST_LOCK_ID})
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(engine)
        yield
        Base.metadata.drop_all(engine)
    finally:
        lock_conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": TEST_LOCK_ID})
        lock_conn.close()


@pytest.fixture()
def db(_tables):
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        # Wipe all data after every test so tests don't affect each other
        names = ", ".join(t.name for t in Base.metadata.sorted_tables)
        with engine.begin() as conn:
            conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def make_user(db):
    def _make(
        email,
        role="user",
        password="Password123!",
        name="Test User",
        phone="+64 21 555 0100",
        contact_hours="9am to 5pm",
    ):
        user = User(
            name=name,
            email=email,
            password_hash=hash_password(password),
            role=role,
            phone=phone,
            contact_hours=contact_hours,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    return _make


@pytest.fixture()
def auth_headers(client):
    def _headers(email, password="Password123!"):
        response = client.post("/auth/login", data={"username": email, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _headers


@pytest.fixture(autouse=True)
def _ai_off(monkeypatch):
    """Tests must never call a real model or touch the dev database via background jobs."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_provider", "off")


@pytest.fixture()
def session_factory(db):
    return TestingSessionLocal


@pytest.fixture(autouse=True)
def _ai_off(monkeypatch):
    """Tests must never call a real model or touch the dev database via background jobs."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "llm_provider", "off")


@pytest.fixture(autouse=True)
def _embeddings_mock(monkeypatch):
    """Tests never call a real embedding model."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "embedding_provider", "mock")


@pytest.fixture(autouse=True)
def _email_off(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "smtp_host", "")


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.core.rate_limit import reset_rate_limits

    reset_rate_limits()
