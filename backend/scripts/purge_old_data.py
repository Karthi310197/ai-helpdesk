"""Delete old operational data. Tickets, comments and users are never touched.

    docker compose exec api python -m scripts.purge_old_data --days 30 --dry-run
    docker compose exec api python -m scripts.purge_old_data --days 30

Removes AI call logs and finished (sent or failed) outbox events older than N days.
Pending outbox events are kept, because they have not been delivered yet.
"""

import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select

from app.core.db import SessionLocal
from app.models import AILog, OutboxEvent


def purge(db, days: int, dry_run: bool = False) -> dict[str, int]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    targets = {
        "ai_logs": (AILog, [AILog.created_at < cutoff]),
        "outbox_events": (
            OutboxEvent,
            [OutboxEvent.created_at < cutoff, OutboxEvent.status.in_(["sent", "failed"])],
        ),
    }
    counts: dict[str, int] = {}
    for name, (model, conditions) in targets.items():
        if dry_run:
            counts[name] = (
                db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0
            )
        else:
            counts[name] = db.execute(delete(model).where(*conditions)).rowcount or 0
    if not dry_run:
        db.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete old operational data")
    parser.add_argument("--days", type=int, default=30, help="keep this many days (default 30)")
    parser.add_argument("--dry-run", action="store_true", help="only count what would be deleted")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")
    with SessionLocal() as db:
        counts = purge(db, args.days, args.dry_run)
    verb = "Would delete" if args.dry_run else "Deleted"
    print(f"{verb} " + ", ".join(f"{n} {name}" for name, n in counts.items()))


if __name__ == "__main__":
    main()
