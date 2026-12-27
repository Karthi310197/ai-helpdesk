import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.config import settings
from app.core.db import get_db
from app.models import Change, ChangeHistory, OutboxEvent, Problem, User
from app.schemas.change import (
    ChangeCreate,
    ChangeDetail,
    ChangeHistoryOut,
    ChangeOut,
    ChangePage,
    ChangeStatus,
    ChangeUpdate,
    TransitionIn,
)

router = APIRouter(prefix="/changes", tags=["changes"])

staff = require_role("agent", "admin")
TRANSITIONS = {
    "draft": ["submitted", "cancelled"],
    "submitted": ["approved", "rejected", "cancelled"],
    "approved": ["scheduled", "cancelled"],
    "scheduled": ["implementing", "cancelled"],
    "implementing": ["implemented", "cancelled"],
    "implemented": ["closed"],
    "rejected": ["draft", "cancelled"],
    "closed": [],
    "cancelled": [],
}
DECISIONS = ("approved", "rejected")
NEEDS_NOTE = ("rejected", "cancelled", "closed")
ACTIVE = ("submitted", "approved", "scheduled", "implementing")
REQUIRED_TO_SUBMIT = {
    "reason": "reason",
    "implementation_plan": "implementation plan",
    "rollback_plan": "rollback plan",
    "planned_start": "planned start",
    "planned_end": "planned end",
}


def _change(db: Session, change_id: int, *, lock: bool = False) -> Change:
    change = db.get(Change, change_id, with_for_update=lock)
    if change is None:
        raise HTTPException(status_code=404, detail="Change not found")
    return change


def _can_decide(change: Change, user: User) -> bool:
    return user.role == "admin" and user.id not in (change.created_by_id, change.submitted_by_id)


def _check_rules(change_type, risk, start, end) -> None:
    if change_type == "standard" and risk != "low":
        raise HTTPException(status_code=422, detail="A standard change must be low risk")
    if start and end and end <= start:
        raise HTTPException(status_code=422, detail="The planned end must be after the start")


def _problem_id(db: Session, number: str | None) -> int | None:
    if not number:
        return None
    found = db.scalar(select(Problem.id).where(func.upper(Problem.number) == number.upper()))
    if found is None:
        raise HTTPException(status_code=404, detail="No problem with that number")
    return found


def _record(db: Session, change: Change, user: User, to: str, note: str | None = None) -> None:
    db.add(
        ChangeHistory(
            change_id=change.id,
            changed_by_id=user.id,
            from_status=change.status,
            to_status=to,
            note=note,
        )
    )
    change.status = to


def _local(value: datetime | None) -> str:
    if value is None:
        return "not set"
    return value.astimezone(ZoneInfo(settings.business_timezone)).strftime("%a %d %b %H:%M %Z")


def _email(db: Session, change: Change, event_type: str, to: str, note: str | None = None) -> None:
    if not settings.smtp_host:
        return
    payload = {
        "event_id": uuid.uuid4().hex,
        "event_type": event_type,
        "to": to,
        "note": note,
        "change": {
            "id": change.id,
            "number": change.number,
            "title": change.title,
            "change_type": change.change_type,
            "risk": change.risk,
            "planned_start": _local(change.planned_start),
            "planned_end": _local(change.planned_end),
        },
    }
    db.add(OutboxEvent(channel="email", event_type=event_type, payload=payload))


def _detail(db: Session, change: Change, user: User) -> ChangeDetail:
    db.refresh(change)
    out = ChangeDetail.model_validate(change)
    rows = db.scalars(
        select(ChangeHistory).where(ChangeHistory.change_id == change.id).order_by(ChangeHistory.id)
    )
    out.history = [ChangeHistoryOut.model_validate(r) for r in rows]
    out.allowed_transitions = [
        to for to in TRANSITIONS[change.status] if to not in DECISIONS or _can_decide(change, user)
    ]
    if change.status in ("draft", *ACTIVE) and change.planned_start and change.planned_end:
        out.overlaps = list(
            db.scalars(
                select(Change.number)
                .where(
                    Change.id != change.id,
                    Change.status.in_(ACTIVE),
                    Change.planned_start < change.planned_end,
                    Change.planned_end > change.planned_start,
                )
                .order_by(Change.id)
            )
        )
    return out


@router.post("", response_model=ChangeDetail, status_code=201)
def create_change(data: ChangeCreate, db: Session = Depends(get_db), user: User = Depends(staff)):
    _check_rules(data.change_type, data.risk, data.planned_start, data.planned_end)
    problem_id = _problem_id(db, data.problem_number)
    change = Change(
        **data.model_dump(exclude={"problem_number"}),
        problem_id=problem_id,
        created_by_id=user.id,
    )
    db.add(change)
    db.flush()
    db.add(ChangeHistory(change_id=change.id, changed_by_id=user.id, to_status="draft"))
    db.commit()
    return _detail(db, change, user)


@router.get("", response_model=ChangePage)
def list_changes(
    status_filter: ChangeStatus | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=100),
    db: Session = Depends(get_db),
    _: User = Depends(staff),
):
    conditions = []
    if status_filter:
        conditions.append(Change.status == status_filter)
    if q and q.strip():
        term = q.strip()
        conditions.append(
            or_(
                Change.number.istartswith(term, autoescape=True),
                Change.title.icontains(term, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(Change).where(*conditions)) or 0
    rows = db.scalars(select(Change).where(*conditions).order_by(Change.id.desc()).limit(100))
    return ChangePage(items=[ChangeOut.model_validate(r) for r in rows], total=total)


@router.get("/{change_id}", response_model=ChangeDetail)
def get_change(change_id: int, db: Session = Depends(get_db), user: User = Depends(staff)):
    return _detail(db, _change(db, change_id), user)


@router.patch("/{change_id}", response_model=ChangeDetail)
def update_change(
    change_id: int,
    data: ChangeUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    change = _change(db, change_id, lock=True)
    updates = data.model_dump(exclude_unset=True)
    for field in ("title", "change_type", "risk"):
        if field in updates and updates[field] is None:
            del updates[field]

    if change.status in ("closed", "cancelled"):
        raise HTTPException(status_code=409, detail="This change is finished")
    if change.status != "draft" and set(updates) - {"assignee_id"}:
        raise HTTPException(status_code=409, detail="Only a draft can be edited")
    if updates.get("assignee_id") is not None:
        assignee = db.get(User, updates["assignee_id"])
        if assignee is None or not assignee.is_active or assignee.role not in ("agent", "admin"):
            raise HTTPException(status_code=400, detail="Assignee must be an agent or admin")
    if "problem_number" in updates:
        updates["problem_id"] = _problem_id(db, updates.pop("problem_number"))
    _check_rules(
        updates.get("change_type", change.change_type),
        updates.get("risk", change.risk),
        updates.get("planned_start", change.planned_start),
        updates.get("planned_end", change.planned_end),
    )
    for field, value in updates.items():
        setattr(change, field, value)
    db.commit()
    return _detail(db, change, user)


@router.post("/{change_id}/transition", response_model=ChangeDetail)
def transition_change(
    change_id: int,
    data: TransitionIn,
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    change = _change(db, change_id, lock=True)
    to = data.to
    if to not in TRANSITIONS[change.status]:
        raise HTTPException(status_code=409, detail=f"A {change.status} change cannot move to {to}")
    if to in DECISIONS and not _can_decide(change, user):
        raise HTTPException(
            status_code=403, detail="Only an admin who did not create or submit it can decide"
        )
    if to in NEEDS_NOTE and not data.note:
        raise HTTPException(status_code=422, detail="Add a note first")
    if to == "submitted":
        missing = [
            label for field, label in REQUIRED_TO_SUBMIT.items() if not getattr(change, field)
        ]
        if missing:
            raise HTTPException(
                status_code=422, detail=f"Add these before submitting: {', '.join(missing)}"
            )
        _check_rules(change.change_type, change.risk, change.planned_start, change.planned_end)

    now = datetime.now(timezone.utc)
    _record(db, change, user, to, data.note)
    if to == "submitted":
        change.submitted_by_id = user.id
        if change.change_type == "standard":
            _record(db, change, user, "approved", "Standard change: approved automatically")
            change.approved_at = now
        else:
            admins = db.scalars(
                select(User).where(
                    User.role == "admin",
                    User.is_active,
                    User.id.not_in([change.created_by_id, user.id]),
                )
            )
            for admin in admins:
                _email(db, change, "change.approval_requested", admin.email)
    elif to in DECISIONS:
        if to == "approved":
            change.approved_by_id = user.id
            change.approved_at = now
        _email(db, change, f"change.{to}", change.created_by.email, data.note)
    elif to == "draft":
        change.submitted_by_id = None
        change.approved_by_id = None
        change.approved_at = None
    db.commit()
    return _detail(db, change, user)
