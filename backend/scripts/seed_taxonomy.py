"""Create or update departments and categories from data/taxonomy.json.

    docker compose exec api python -m scripts.seed_taxonomy

Safe to repeat. It only adds and renames. It never deletes, and it never changes the
"active" flag of an existing row.
"""

import json
from pathlib import Path

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Category, Department

FILE = Path(__file__).resolve().parent.parent / "data" / "taxonomy.json"


def _upsert_category(db, slug, name, parent_id, order, created) -> Category:
    row = db.scalar(select(Category).where(Category.slug == slug))
    if row is None:
        row = Category(slug=slug, name=name, parent_id=parent_id, sort_order=order)
        db.add(row)
        created["categories"] += 1
    else:
        row.name, row.parent_id, row.sort_order = name, parent_id, order
    db.flush()
    return row


def sync(db, data: dict) -> dict[str, int]:
    created = {"departments": 0, "categories": 0}
    for order, name in enumerate(data.get("departments", [])):
        row = db.scalar(select(Department).where(Department.name == name))
        if row is None:
            db.add(Department(name=name, sort_order=order))
            created["departments"] += 1
        else:
            row.sort_order = order
    for order, parent_data in enumerate(data.get("categories", [])):
        parent = _upsert_category(
            db, parent_data["slug"], parent_data["name"], None, order, created
        )
        for child_order, child in enumerate(parent_data.get("children", [])):
            _upsert_category(db, child["slug"], child["name"], parent.id, child_order, created)
    db.commit()
    return created


def main() -> None:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    with SessionLocal() as db:
        created = sync(db, data)
    print(f"Created {created['departments']} departments and {created['categories']} categories")


if __name__ == "__main__":
    main()
