from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import Problem, ProblemHistory, Ticket, User
from app.schemas.problem import (
    IncidentLinkIn,
    ProblemCreate,
    ProblemDetail,
    ProblemHistoryOut,
    ProblemOut,
    ProblemPage,
    ProblemRef,
    ProblemStatus,
    ProblemUpdate,
)
from app.services.taxonomy_service import validate_classification

router = APIRouter(prefix="/problems", tags=["problems"])

staff = require_role("agent", "admin")
STAFF_ROLES = ("agent", "admin")
TRANSITIONS = {
    "new": ["investigating", "known_error"],
    "investigating": ["known_error", "resolved"],
    "known_error": ["investigating", "resolved"],
    "resolved": ["investigating", "closed"],
    "closed": [],
}
NEEDS_ROOT_CAUSE = ("known_error", "resolved")


def _problem(db: Session, problem_id: int, *, lock: bool = False) -> Problem:
    problem = db.get(Problem, problem_id, with_for_update=lock)
    if problem is None:
        raise HTTPException(status_code=404, detail="Problem not found")
    return problem


def _editable(db: Session, problem_id: int) -> Problem:
    problem = _problem(db, problem_id, lock=True)
    if problem.status == "closed":
        raise HTTPException(status_code=409, detail="Closed problems cannot be changed")
    return problem


def _linkable_incident(db: Session, number: str, problem_id: int | None) -> Ticket:
    ticket = db.scalar(
        select(Ticket).where(func.upper(Ticket.number) == number.upper()).with_for_update()
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="No ticket with that number")
    if ticket.ticket_type != "incident":
        raise HTTPException(status_code=422, detail="Only incidents can be linked to a problem")
    if ticket.problem_id is not None and ticket.problem_id != problem_id:
        raise HTTPException(status_code=409, detail="That incident belongs to another problem")
    return ticket


def _check_category(db: Session, category: str | None) -> None:
    message = validate_classification(db, category, None)
    if message:
        raise HTTPException(status_code=422, detail=message)


def _detail(db: Session, problem: Problem) -> ProblemDetail:
    db.refresh(problem)
    out = ProblemDetail.model_validate(problem)
    out.incident_count = len(out.incidents)
    rows = db.scalars(
        select(ProblemHistory)
        .where(ProblemHistory.problem_id == problem.id)
        .order_by(ProblemHistory.id)
    )
    out.history = [ProblemHistoryOut.model_validate(r) for r in rows]
    out.allowed_transitions = TRANSITIONS[problem.status]
    return out


@router.post("", response_model=ProblemDetail, status_code=201)
def create_problem(data: ProblemCreate, db: Session = Depends(get_db), user: User = Depends(staff)):
    _check_category(db, data.category)
    # Check the incident first, so a bad number never leaves a half-made problem behind
    incident = _linkable_incident(db, data.incident_number, None) if data.incident_number else None
    problem = Problem(
        title=data.title,
        description=data.description,
        priority=data.priority,
        category=data.category,
        created_by_id=user.id,
    )
    db.add(problem)
    db.flush()
    db.add(ProblemHistory(problem_id=problem.id, changed_by_id=user.id, to_status="new"))
    if incident is not None:
        incident.problem_id = problem.id
    db.commit()
    return _detail(db, problem)


@router.get("", response_model=ProblemPage)
def list_problems(
    status_filter: ProblemStatus | None = Query(None, alias="status"),
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _: User = Depends(staff),
):
    conditions = []
    if status_filter:
        conditions.append(Problem.status == status_filter)
    if q and q.strip():
        term = q.strip()
        conditions.append(
            or_(
                Problem.number.istartswith(term, autoescape=True),
                Problem.title.icontains(term, autoescape=True),
            )
        )
    total = db.scalar(select(func.count()).select_from(Problem).where(*conditions)) or 0
    problems = db.scalars(
        select(Problem)
        .where(*conditions)
        .order_by(Problem.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    counts = dict(
        db.execute(
            select(Ticket.problem_id, func.count())
            .where(Ticket.problem_id.in_([p.id for p in problems]))
            .group_by(Ticket.problem_id)
        ).all()
    )
    items = []
    for problem in problems:
        item = ProblemOut.model_validate(problem)
        item.incident_count = counts.get(problem.id, 0)
        items.append(item)
    return ProblemPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/for-ticket/{ticket_id}", response_model=ProblemRef | None)
def problem_for_ticket(ticket_id: int, db: Session = Depends(get_db), _: User = Depends(staff)):
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return db.get(Problem, ticket.problem_id) if ticket.problem_id else None


@router.get("/{problem_id}", response_model=ProblemDetail)
def get_problem(problem_id: int, db: Session = Depends(get_db), _: User = Depends(staff)):
    return _detail(db, _problem(db, problem_id))


@router.patch("/{problem_id}", response_model=ProblemDetail)
def update_problem(
    problem_id: int,
    data: ProblemUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    problem = _editable(db, problem_id)
    changes = data.model_dump(exclude_unset=True)
    for field in ("title", "description", "status", "priority"):
        if field in changes and changes[field] is None:
            del changes[field]

    if "category" in changes:
        _check_category(db, changes["category"])
    if changes.get("assignee_id") is not None:
        assignee = db.get(User, changes["assignee_id"])
        if assignee is None or not assignee.is_active or assignee.role not in STAFF_ROLES:
            raise HTTPException(status_code=400, detail="Assignee must be an agent or admin")

    old_status = problem.status
    new_status = changes.get("status", old_status)
    if new_status != old_status and new_status not in TRANSITIONS[old_status]:
        raise HTTPException(
            status_code=409, detail=f"A {old_status} problem cannot move to {new_status}"
        )
    if new_status in NEEDS_ROOT_CAUSE and not changes.get("root_cause", problem.root_cause):
        raise HTTPException(status_code=422, detail="Add the root cause first")

    if new_status != old_status:
        db.add(
            ProblemHistory(
                problem_id=problem.id,
                changed_by_id=user.id,
                from_status=old_status,
                to_status=new_status,
            )
        )
        if new_status == "resolved":
            problem.resolved_at = datetime.now(timezone.utc)
        elif new_status != "closed":
            problem.resolved_at = None

    for field, value in changes.items():
        setattr(problem, field, value)
    db.commit()
    return _detail(db, problem)


@router.post("/{problem_id}/incidents", response_model=ProblemDetail)
def link_incident(
    problem_id: int,
    data: IncidentLinkIn,
    db: Session = Depends(get_db),
    _: User = Depends(staff),
):
    problem = _editable(db, problem_id)
    _linkable_incident(db, data.number, problem.id).problem_id = problem.id
    db.commit()
    return _detail(db, problem)


@router.delete("/{problem_id}/incidents/{ticket_id}", response_model=ProblemDetail)
def unlink_incident(
    problem_id: int, ticket_id: int, db: Session = Depends(get_db), _: User = Depends(staff)
):
    problem = _editable(db, problem_id)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.problem_id != problem.id:
        raise HTTPException(status_code=404, detail="That incident is not linked to this problem")
    ticket.problem_id = None
    db.commit()
    return _detail(db, problem)
