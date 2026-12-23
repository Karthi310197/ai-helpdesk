from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_role
from app.core.db import get_db
from app.models import User
from app.schemas.user import ProfileOut, ProfileUpdate, UserOut
from app.services.taxonomy_service import validate_department

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_role("agent", "admin")),
):
    """Agent-only endpoint, used to pick who to assign tickets to."""
    return list(db.scalars(select(User).where(User.role != "system").order_by(User.id)))


@router.get("/me", response_model=ProfileOut)
def my_profile(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=ProfileOut)
def update_my_profile(
    data: ProfileUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name") is None:
        changes.pop("name", None)  # a name cannot be cleared
    problem = validate_department(db, changes.get("department_id"))
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    for field, value in changes.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user
