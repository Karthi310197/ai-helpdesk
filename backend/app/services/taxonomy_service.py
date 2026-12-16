from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, Department


def validate_department(db: Session, department_id: int | None) -> str | None:
    """An error message, or None when the department is fine (or not given)."""
    if department_id is None:
        return None
    row = db.get(Department, department_id)
    if row is None or not row.active:
        return "Unknown department"
    return None


def validate_classification(
    db: Session, category: str | None, subcategory: str | None
) -> str | None:
    """An error message, or None when the category and subcategory are valid together."""
    if subcategory and not category:
        return "Choose a category before choosing a subcategory"
    if not category:
        return None
    parent = db.scalar(
        select(Category).where(
            Category.slug == category, Category.parent_id.is_(None), Category.active.is_(True)
        )
    )
    if parent is None:
        return f"Unknown category '{category}'"
    if subcategory:
        child = db.scalar(
            select(Category).where(
                Category.slug == subcategory,
                Category.parent_id == parent.id,
                Category.active.is_(True),
            )
        )
        if child is None:
            return f"'{subcategory}' is not a subcategory of '{category}'"
    return None
