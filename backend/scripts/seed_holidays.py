"""Load public holidays from data/holidays.json. Safe to repeat.

    docker compose exec api python -m scripts.seed_holidays

The file is a list like:
    [{"date": "2026-12-25", "name": "Christmas Day"}]
Take the dates from an official government source. Observed dates move when a holiday
falls on a weekend, so do not guess them.
"""

import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import BusinessHoliday

FILE = Path(__file__).resolve().parent.parent / "data" / "holidays.json"


def main() -> None:
    items = json.loads(FILE.read_text(encoding="utf-8"))
    created = 0
    with SessionLocal() as db:
        for item in items:
            day = date.fromisoformat(item["date"])
            row = db.scalar(select(BusinessHoliday).where(BusinessHoliday.day == day))
            if row is None:
                db.add(BusinessHoliday(day=day, name=item["name"]))
                created += 1
            else:
                row.name = item["name"]
        db.commit()
    print(f"Holidays: {created} added, {len(items) - created} already there")


if __name__ == "__main__":
    main()
