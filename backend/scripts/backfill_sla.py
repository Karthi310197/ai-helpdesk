"""Give existing tickets an SLA clock, or recalculate open ones after a calendar change.

    docker compose exec api python -m scripts.backfill_sla --dry-run
    docker compose exec api python -m scripts.backfill_sla
    docker compose exec api python -m scripts.backfill_sla --rebuild-open

Tickets that are already overdue are marked as alerted, so the monitor does not
send a flood of old warnings and escalations the first time it runs.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Ticket, TicketStatusHistory
from app.services import sla_service


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill or rebuild SLA clocks")
    parser.add_argument(
        "--dry-run", action="store_true", help="show what would change, save nothing"
    )
    parser.add_argument(
        "--rebuild-open",
        action="store_true",
        help="recalculate open tickets that already have a clock (after a holiday, hours or target change)",
    )
    args = parser.parse_args()

    now = datetime.now(timezone.utc)
    states: Counter = Counter()
    with SessionLocal() as db:
        calendar = sla_service.load_calendar(db)
        query = select(Ticket).order_by(Ticket.id)
        if args.rebuild_open:
            query = query.where(Ticket.status.not_in(("resolved", "closed")))
        else:
            query = query.where(Ticket.sla_due_at.is_(None))
        for ticket in db.scalars(query).all():
            rows = db.execute(
                select(
                    TicketStatusHistory.from_status,
                    TicketStatusHistory.to_status,
                    TicketStatusHistory.created_at,
                )
                .where(TicketStatusHistory.ticket_id == ticket.id)
                .order_by(TicketStatusHistory.id)
            ).all()
            history = [(r.from_status, r.to_status, r.created_at) for r in rows]
            if args.rebuild_open:  # apply the current target for the ticket's priority
                ticket.sla_target_minutes = sla_service.target_minutes(calendar, ticket.priority)
            sla_service.initialise_from_history(ticket, history, calendar, now)
            states[sla_service.sla_state(ticket, calendar, now)] += 1
        if args.dry_run:
            db.rollback()
        else:
            db.commit()
    verb = "Would update" if args.dry_run else "Updated"
    print(f"{verb} {sum(states.values())} tickets: {dict(states)}")


if __name__ == "__main__":
    main()
