import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_role
from app.core.db import get_db
from app.core.security import hash_password
from app.models import Ticket, User, group_members
from app.schemas.user import (
    AccountCreate,
    AccountOut,
    AccountUpdate,
    AccountUpdateResult,
    ProfileOut,
    ProfileUpdate,
    UserOut,
)
from app.services.taxonomy_service import validate_department

router = APIRouter(prefix="/users", tags=["users"])
logger = logging.getLogger(__name__)

admin_only = require_role("admin")


@router.get("", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_role("agent", "admin")),
):
    """Agent-only endpoint, used to pick who to assign tickets to."""
    query = select(User).where(User.role != "system", User.is_active).order_by(User.id)
    return list(db.scalars(query))


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    """Every account, including disabled ones, for the Users screen."""
    return list(db.scalars(select(User).where(User.role != "system").order_by(User.id)))


@router.post("", response_model=AccountOut, status_code=201)
def create_account(
    data: AccountCreate, db: Session = Depends(get_db), admin: User = Depends(admin_only)
):
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        name=data.name, email=email, password_hash=hash_password(data.password), role=data.role
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info("Admin %s created account %s with role %s", admin.id, user.id, user.role)
    return user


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


# Keep this below /me, so that "me" is never read as an id
@router.patch("/{user_id}", response_model=AccountUpdateResult)
def update_account(
    user_id: int,
    data: AccountUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
):
    user = db.get(User, user_id)
    if user is None or user.role == "system":
        raise HTTPException(status_code=404, detail="User not found")
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}

    # An admin cannot lock themselves out, so there is always at least one admin left
    if user.id == admin.id and (
        changes.get("role", user.role) != user.role or changes.get("is_active") is False
    ):
        raise HTTPException(
            status_code=409, detail="You cannot change your own role or disable yourself"
        )

    password = changes.pop("password", None)
    if password is not None:
        user.password_hash = hash_password(password)
        user.token_version += 1
    for field, value in changes.items():
        setattr(user, field, value)

    # Open tickets must not stay with someone who can no longer work on them
    unassigned = 0
    if not user.is_active or user.role == "user":
        unassigned = db.execute(
            update(Ticket)
            .where(Ticket.assignee_id == user.id, Ticket.status.not_in(("resolved", "closed")))
            .values(assignee_id=None)
        ).rowcount
    if user.role == "user":  # only staff belong to assignment groups
        db.execute(delete(group_members).where(group_members.c.user_id == user.id))
    db.commit()
    db.refresh(user)
    logger.info(
        "Admin %s changed account %s: %s%s",
        admin.id,
        user.id,
        changes,
        " and the password" if password else "",
    )
    result = AccountUpdateResult.model_validate(user)
    result.unassigned_tickets = unassigned
    return result
