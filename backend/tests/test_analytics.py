from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.api import analytics as analytics_api
from app.api import self_service
from app.core.config import settings
from app.models import ArticleFeedback, HelpEvent, KnowledgeArticle, Ticket
from app.services import analytics_service
from app.services.embedding_service import EmbeddingUnavailable, embed_texts
from app.services.kb_service import article_text


@pytest.fixture(autouse=True)
def analytics_settings(monkeypatch):
    monkeypatch.setattr(settings, "embedding_provider", "mock")
    monkeypatch.setattr(settings, "kb_min_similarity", 0.2)
    analytics_api._last_gap_run.clear()
    self_service._recent_requests.clear()


@pytest.fixture()
def staff(make_user, auth_headers):
    make_user("agent@example.com", role="agent")
    return auth_headers("agent@example.com")


def add_ticket(db, requester, title="Printer jam", description="d", **values):
    ticket = Ticket(title=title, description=description, requester_id=requester.id, **values)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


def make_article(db, title="VPN will not connect"):
    symptoms = "The VPN times out from home or a remote location."
    tags = ["vpn", "remote", "timeout"]
    [vector] = embed_texts([article_text(title, symptoms, tags)])
    article = KnowledgeArticle(
        title=title,
        category="network",
        symptoms=symptoms,
        steps="1. Check your internet.\n2. Restart the VPN client.",
        tags=tags,
        embedding=vector,
    )
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


def summary(client, headers, days=30):
    response = client.get(f"/analytics/summary?days={days}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# --- access and validation -----------------------------------------------------


def test_endpoints_are_staff_only(client, make_user, auth_headers):
    make_user("user@example.com")
    for path in ("/analytics/summary", "/analytics/knowledge-gaps"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=auth_headers("user@example.com")).status_code == 403


def test_days_must_be_in_range(client, staff):
    assert client.get("/analytics/summary?days=0", headers=staff).status_code == 422
    assert client.get("/analytics/summary?days=400", headers=staff).status_code == 422


# --- the summary -----------------------------------------------------------------


def test_empty_database_gives_zeros_and_no_rates(client, staff):
    body = summary(client, staff, days=7)
    assert body["totals"] == {"created": 0, "resolved": 0, "open_now": 0, "triaged": 0}
    assert len(body["daily"]) == 7
    assert body["resolution"] == {"resolved_count": 0, "avg_hours": None, "median_hours": None}
    assert body["self_service"]["deflection_rate"] is None
    assert body["articles"] == []


def test_counts_and_period_filter(client, db, make_user, staff):
    requester = make_user("user@example.com")
    now = datetime.now(timezone.utc)
    add_ticket(
        db,
        requester,
        status="open",
        priority="high",
        category="network",
        created_at=now - timedelta(hours=1),
    )
    add_ticket(db, requester, status="new", created_at=now - timedelta(hours=2), ai_summary="x")
    add_ticket(
        db,
        requester,
        status="closed",
        created_at=now - timedelta(days=60),
        resolved_at=now - timedelta(days=59),
    )
    body = summary(client, staff, days=30)
    assert body["totals"]["created"] == 2
    assert body["totals"]["open_now"] == 2
    assert body["totals"]["triaged"] == 1
    assert body["by_status_now"]["closed"] == 1  # all time, ignores the period
    assert body["by_priority"]["high"] == 1
    assert body["by_priority"]["medium"] == 1
    assert body["by_category"] == {"network": 1, "uncategorized": 1}
    assert sum(d["created"] for d in body["daily"]) == 2


def test_resolution_times(client, db, make_user, staff):
    requester = make_user("user@example.com")
    now = datetime.now(timezone.utc)
    add_ticket(
        db, requester, status="resolved", created_at=now - timedelta(hours=10), resolved_at=now
    )
    add_ticket(
        db, requester, status="resolved", created_at=now - timedelta(hours=4), resolved_at=now
    )
    body = summary(client, staff, days=7)
    assert body["totals"]["resolved"] == 2
    assert body["resolution"] == {"resolved_count": 2, "avg_hours": 7.0, "median_hours": 7.0}


def test_self_service_numbers(client, db, make_user, staff):
    user = make_user("user@example.com")
    article = make_article(db)
    for matched in (True, True, True, False):
        db.add(
            HelpEvent(
                user_id=user.id, matched=matched, top_article_id=article.id, top_similarity=0.7
            )
        )
    db.add_all(
        [
            ArticleFeedback(article_id=article.id, helped=True),
            ArticleFeedback(article_id=article.id, helped=True),
            ArticleFeedback(article_id=article.id, helped=False),
        ]
    )
    db.commit()
    body = summary(client, staff)
    ss = body["self_service"]
    assert (ss["asked"], ss["answered"], ss["no_match"]) == (4, 3, 1)
    assert (ss["feedback_yes"], ss["feedback_no"]) == (2, 1)
    assert ss["answer_rate"] == 0.75
    assert ss["feedback_rate"] == 1.0
    assert ss["solved_rate_of_responses"] == 0.667
    assert ss["deflection_rate"] == 0.5
    assert body["articles"][0]["yes"] == 2
    assert body["articles"][0]["no"] == 1
    assert body["articles"][0]["helped_rate"] == 0.667


def test_articles_without_feedback_are_still_listed(client, db, staff):
    make_article(db)
    article = summary(client, staff)["articles"][0]
    assert (article["yes"], article["no"], article["helped_rate"]) == (0, 0, None)


def test_asking_for_help_is_logged(client, db, make_user, auth_headers):
    make_user("user@example.com")
    make_article(db)
    headers = auth_headers("user@example.com")

    def ask(text):
        return client.post("/help/ask", json={"message": text}, headers=headers)

    assert ask("my vpn times out from home").status_code == 200
    assert ask("what is the best pizza near the office").status_code == 200
    db.expire_all()
    events = list(db.scalars(select(HelpEvent).order_by(HelpEvent.id)))
    assert [e.matched for e in events] == [True, False]
    assert events[0].top_article_id is not None


# --- knowledge gaps ------------------------------------------------------------------


def test_knowledge_gaps_groups_uncovered_tickets(client, db, make_user, staff):
    requester = make_user("user@example.com")
    make_article(db)
    add_ticket(
        db,
        requester,
        title="VPN will not connect from home",
        description="The VPN times out from home",
        category="network",
    )
    add_ticket(
        db,
        requester,
        title="Lunch menu question",
        description="What pizza is served on Friday",
        category="other",
    )
    body = client.get("/analytics/knowledge-gaps?days=30", headers=staff).json()
    assert body["checked"] == 2
    assert body["uncovered"] == 1
    assert body["coverage_rate"] == 0.5
    assert body["groups"][0]["category"] == "other"
    assert body["groups"][0]["examples"] == ["Lunch menu question"]


def test_gap_report_has_a_cooldown(client, staff):
    assert client.get("/analytics/knowledge-gaps", headers=staff).status_code == 200
    assert client.get("/analytics/knowledge-gaps", headers=staff).status_code == 429


def test_gap_report_survives_an_embedding_outage(client, db, make_user, staff, monkeypatch):
    add_ticket(db, make_user("user@example.com"))

    def boom(*args, **kwargs):
        raise EmbeddingUnavailable("down")

    monkeypatch.setattr(analytics_service, "embed_texts", boom)
    assert client.get("/analytics/knowledge-gaps", headers=staff).status_code == 503


# --- helpers ----------------------------------------------------------------------------


def test_period_start_covers_whole_days():
    now = datetime(2026, 12, 16, 15, 30, tzinfo=timezone.utc)
    assert analytics_service.period_start(1, now) == datetime(2026, 12, 16, tzinfo=timezone.utc)
    assert analytics_service.period_start(7, now) == datetime(2026, 12, 10, tzinfo=timezone.utc)


def test_rate_handles_zero_and_caps_at_one():
    assert analytics_service._rate(1, 0) is None
    assert analytics_service._rate(5, 3) == 1.0
