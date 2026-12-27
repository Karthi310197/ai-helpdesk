from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_role
from app.core.db import get_db
from app.models import AssignmentGroup, User
from app.schemas.group import GroupIn, GroupOut

router = APIRouter(prefix="/groups", tags=["groups"])

staff = require_role("agent", "admin")
admin_only = require_role("admin")


def to_out(group: AssignmentGroup) -> GroupOut:
    out = GroupOut.model_validate(group)
    active = {u.id for u in group.members if u.is_active}
    out.members = [m for m in out.members if m.id in active]
    return out


def apply(db: Session, group: AssignmentGroup, data: GroupIn) -> GroupOut:
    """Create or update: `group` is new when it has no id yet."""
    same_name = select(AssignmentGroup.id).where(
        func.lower(AssignmentGroup.name) == data.name.lower()
    )
    if group.id is not None:
        same_name = same_name.where(AssignmentGroup.id != group.id)
    if db.scalar(same_name) is not None:
        raise HTTPException(status_code=409, detail="There is already a group with that name")
    wanted = set(data.member_ids)
    members = list(db.scalars(select(User).where(User.id.in_(wanted))))
    if len(members) != len(wanted) or any(u.role not in ("agent", "admin") for u in members):
        raise HTTPException(status_code=422, detail="Members must be agents or admins")
    db.add(group)
    group.name = data.name
    group.description = data.description
    group.members = members
    db.commit()
    db.refresh(group)
    return to_out(group)


def get_group(db: Session, group_id: int) -> AssignmentGroup:
    group = db.get(AssignmentGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


@router.get("", response_model=list[GroupOut])
def list_groups(db: Session = Depends(get_db), _: User = Depends(staff)):
    groups = db.scalars(
        select(AssignmentGroup)
        .options(selectinload(AssignmentGroup.members))
        .order_by(AssignmentGroup.name)
    )
    return [to_out(group) for group in groups]


@router.post("", response_model=GroupOut, status_code=201)
def create_group(data: GroupIn, db: Session = Depends(get_db), _: User = Depends(admin_only)):
    return apply(db, AssignmentGroup(), data)


@router.put("/{group_id}", response_model=GroupOut)
def update_group(
    group_id: int, data: GroupIn, db: Session = Depends(get_db), _: User = Depends(admin_only)
):
    return apply(db, get_group(db, group_id), data)


@router.delete("/{group_id}")
def delete_group(group_id: int, db: Session = Depends(get_db), _: User = Depends(admin_only)):
    """Its tickets stay, they just no longer belong to a group."""
    db.delete(get_group(db, group_id))
    db.commit()
    return {"status": "deleted"}
