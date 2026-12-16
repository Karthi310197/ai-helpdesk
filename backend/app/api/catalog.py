from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import Category, Department, User
from app.schemas.catalog import CategoryOut, DepartmentOut, SubcategoryOut

router = APIRouter(tags=["catalog"])


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return list(
        db.scalars(
            select(Department)
            .where(Department.active.is_(True))
            .order_by(Department.sort_order, Department.name)
        )
    )


@router.get("/categories", response_model=list[CategoryOut])
def category_tree(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    rows = db.scalars(
        select(Category)
        .where(Category.active.is_(True))
        .order_by(Category.sort_order, Category.name)
    ).all()
    children: dict[int, list[SubcategoryOut]] = {}
    for row in rows:
        if row.parent_id is not None:
            children.setdefault(row.parent_id, []).append(
                SubcategoryOut(slug=row.slug, name=row.name)
            )
    return [
        CategoryOut(slug=row.slug, name=row.name, children=children.get(row.id, []))
        for row in rows
        if row.parent_id is None
    ]
