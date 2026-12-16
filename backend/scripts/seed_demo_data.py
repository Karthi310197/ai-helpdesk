"""Create FAKE demo data so the dashboard has something to show.

    docker compose exec api python -m scripts.seed_demo_data
    docker compose exec api python -m scripts.seed_demo_data --clear     (removes it again)

Demo users are demo.requesterN@example.com and cannot log in. Rows are inserted directly,
so no webhooks or emails are queued.
"""

import argparse
import random
import secrets
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import ArticleFeedback, HelpEvent, KnowledgeArticle, Ticket, User

EMAIL_PATTERN = "demo.requester%@example.com"
TEMPLATES = [
    ("VPN will not connect from home", "network"),
    ("Wi-Fi drops every few minutes", "network"),
    ("Shared drive has disappeared", "network"),
    ("Forgot my password", "account"),
    ("Account locked after failed sign-ins", "account"),
    ("Authenticator codes lost with my old phone", "account"),
    ("Laptop will not turn on", "hardware"),
    ("Printer keeps jamming", "hardware"),
    ("Second monitor shows no signal", "hardware"),
    ("Excel crashes on a large file", "software"),
    ("Microphone not working in Teams", "software"),
    ("Outlook is not syncing new email", "email"),
    ("Mailbox is full", "email"),
    ("Where do I find the remote work policy?", "other"),
]


def clear(db) -> None:
    user_ids = list(db.scalars(select(User.id).where(User.email.like(EMAIL_PATTERN))))
    if not user_ids:
        print("No demo data found.")
        return
    ticket_ids = list(db.scalars(select(Ticket.id).where(Ticket.requester_id.in_(user_ids))))
    if ticket_ids:
        db.execute(delete(ArticleFeedback).where(ArticleFeedback.ticket_id.in_(ticket_ids)))
    db.execute(delete(HelpEvent).where(HelpEvent.user_id.in_(user_ids)))
    db.execute(delete(Ticket).where(Ticket.requester_id.in_(user_ids)))
    db.execute(delete(User).where(User.id.in_(user_ids)))
    db.commit()
    print("Demo data removed.")


def seed(db) -> None:
    if db.scalar(select(User.id).where(User.email.like(EMAIL_PATTERN)).limit(1)):
        sys.exit("Demo data already exists. Run with --clear first.")

    rng = random.Random(42)  # same data every time
    now = datetime.now(timezone.utc)

    users = [
        User(
            name=f"Demo Requester {i}",
            email=f"demo.requester{i}@example.com",
            password_hash=hash_password(secrets.token_urlsafe(24)),
            role="user",
        )
        for i in range(1, 6)
    ]
    db.add_all(users)
    db.flush()

    tickets = []
    for _ in range(90):
        title, category = rng.choice(TEMPLATES)
        created = now - timedelta(days=rng.random() * 29.5)
        status = rng.choices(
            ["new", "open", "pending", "resolved", "closed"], weights=[10, 20, 10, 40, 20]
        )[0]
        resolved_at = None
        if status in ("resolved", "closed"):
            resolved_at = min(created + timedelta(hours=rng.uniform(1, 72)), now)
        triaged = rng.random() < 0.7
        confidence = rng.choice([0.3, 0.6, 0.9, 0.9]) if triaged else None
        tickets.append(
            Ticket(
                title=title,
                description="Demo data.",
                status=status,
                priority=rng.choices(["low", "medium", "high", "urgent"], weights=[20, 45, 28, 7])[
                    0
                ],
                category=category if triaged and confidence >= 0.6 else None,
                ai_summary=f"{title}." if triaged else None,
                ai_confidence=confidence,
                requester_id=rng.choice(users).id,
                created_at=created,
                resolved_at=resolved_at,
            )
        )
    db.add_all(tickets)
    db.flush()

    article_ids = list(db.scalars(select(KnowledgeArticle.id)))
    feedback = 0
    for _ in range(120):
        matched = rng.random() < 0.75
        created = now - timedelta(days=rng.random() * 29.5)
        db.add(
            HelpEvent(
                user_id=rng.choice(users).id,
                matched=matched,
                top_article_id=rng.choice(article_ids) if article_ids else None,
                top_similarity=round(
                    rng.uniform(0.62, 0.8) if matched else rng.uniform(0.45, 0.58), 3
                ),
                created_at=created,
            )
        )
        if matched and article_ids and rng.random() < 0.55:
            db.add(
                ArticleFeedback(
                    article_id=rng.choice(article_ids),
                    ticket_id=rng.choice(tickets).id,  # lets --clear find these rows
                    helped=rng.random() < 0.7,
                    created_at=created,
                )
            )
            feedback += 1
    db.commit()
    print(
        f"Created {len(users)} demo users, {len(tickets)} tickets, 120 questions, {feedback} feedback rows."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake demo data for the dashboard")
    parser.add_argument("--clear", action="store_true", help="remove the demo data")
    args = parser.parse_args()
    with SessionLocal() as db:
        clear(db) if args.clear else seed(db)


if __name__ == "__main__":
    main()
