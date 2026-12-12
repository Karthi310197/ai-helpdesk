"""Print drafts so you can judge their quality by eye.

    docker compose exec api python -m scripts.preview_drafts --limit 5
    docker compose exec api python -m scripts.preview_drafts --csv --limit 10
Without --csv it uses the newest tickets in the database. With --csv it uses the labeled
evaluation tickets (nothing is saved).
"""
import argparse
import csv
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import Ticket, User
from app.services.draft_service import build_draft

CSV_FILE = Path(__file__).resolve().parent.parent / "data" / "triage_eval.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview AI reply drafts")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--csv", action="store_true", help="use the evaluation tickets instead")
    args = parser.parse_args()

    with SessionLocal() as db:
        agent = db.scalar(
            select(User).where(User.role.in_(["agent", "admin"])).order_by(User.id)
        )
        if agent is None:
            sys.exit("No agent user found. Run scripts.seed first.")

        if args.csv:
            with CSV_FILE.open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))[: args.limit]
            tickets = [
                Ticket(
                    title=r["title"],
                    description=r["description"],
                    requester=User(name="Alex Example", email="x@example.com"),
                )
                for r in rows
            ]
        else:
            tickets = db.scalars(select(Ticket).order_by(Ticket.id.desc()).limit(args.limit)).all()

        print(f"LLM provider: {settings.llm_provider}   model: {settings.ollama_model}")
        for ticket in tickets:
            draft = build_draft(db, ticket, agent)
            print("=" * 72)
            print(f"{ticket.title}")
            print(
                f"source: {draft['source']} | articles: "
                f"{[a['title'] for a in draft['articles']]} | warnings: {draft['warnings']}\n"
            )
            print(draft["reply"])


if __name__ == "__main__":
    main()