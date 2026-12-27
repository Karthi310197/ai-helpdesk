from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_role
from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import check_rate_limit
from app.models import (
    AssignmentGroup,
    Comment,
    Ticket,
    TicketStatusHistory,
    User,
    group_members,
)
from app.schemas.ticket import (
    CommentCreate,
    CommentOut,
    EscalateIn,
    SelfResolveIn,
    SimilarTicket,
    SlaInfo,
    StatusChangeOut,
    TicketCreate,
    TicketDetail,
    TicketOut,
    TicketPage,
    TicketPriority,
    TicketStatus,
    TicketType,
    TicketUpdate,
)
from app.services import sla_service
from app.services.outbox_service import EXCERPT_CHARS, record_comment_event, record_ticket_events
from app.services.similar_service import similar_resolved
from app.services.sla_service import MAX_ESCALATION_LEVEL
from app.services.taxonomy_service import validate_classification, validate_department
from app.services.triage_service import run_triage

router = APIRouter(prefix="/tickets", tags=["tickets"])

STAFF_ROLES = ("agent", "admin")
CLOSED_STATUSES = ("resolved", "closed")
TicketView = Literal["open", "mine", "my_groups", "unassigned", "at_risk", "breached"]
# Only these changes are copied into webhook payloads. Notes can hold sensitive details
EVENT_FIELDS = {
    "status",
    "priority",
    "category",
    "subcategory",
    "assignee_id",
    "department_id",
    "group_id",
    "resolution_code",
}


def get_ticket_or_404(db: Session, ticket_id: int, user: User) -> Ticket:
    """Regular users only 'see' their own tickets; others look like they don't exist."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or (user.role == "user" and ticket.requester_id != user.id):
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


def _like(text: str) -> str:
    """Escape LIKE wildcards so a search for % or _ matches those characters literally."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def view_conditions(db: Session, view: str, user: User, now: datetime) -> list:
    """The filters behind each queue tab. Every tab shows unfinished tickets only."""
    conditions = [Ticket.status.not_in(CLOSED_STATUSES)]
    if view == "mine":
        conditions.append(Ticket.assignee_id == user.id)
    elif view == "my_groups":
        mine = select(group_members.c.group_id).where(group_members.c.user_id == user.id)
        conditions.append(Ticket.group_id.in_(mine))
    elif view == "unassigned":
        conditions.append(Ticket.assignee_id.is_(None))
    elif view in ("at_risk", "breached"):
        # The SLA clock is stopped while a ticket waits for the requester
        conditions.extend(
            [
                Ticket.status != "pending",
                Ticket.sla_paused_at.is_(None),
                Ticket.sla_due_at.is_not(None),
            ]
        )
        if view == "breached":
            conditions.append(Ticket.sla_due_at < now)
        else:
            calendar = sla_service.load_calendar(db)
            # "At risk" is the last part of each ticket's own target, so it differs by priority
            target = func.coalesce(Ticket.sla_target_minutes, sla_service.target_minutes(calendar))
            targets = db.scalars(
                select(target).where(Ticket.status.not_in(CLOSED_STATUSES)).distinct()
            ).all()
            windows = [
                and_(
                    target == minutes,
                    Ticket.sla_due_at
                    <= calendar.add_business_minutes(now, settings.sla_warn_fraction * minutes),
                )
                for minutes in targets
            ]
            conditions.extend([Ticket.sla_due_at >= now, or_(false(), *windows)])
    return conditions


def to_out(ticket: Ticket, calendar, now: datetime) -> TicketOut:
    out = TicketOut.model_validate(ticket)
    out.sla = SlaInfo(**sla_service.sla_info(ticket, calendar, now))
    return out


@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(
    data: TicketCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_rate_limit(
        "tickets",
        user.id,
        settings.ticket_rate_limit_per_minute,
        "Too many tickets. Please wait a minute.",
    )

    # Anything the form left blank comes from the profile
    contact_name = data.contact_name or user.name
    contact_email = str(data.contact_email) if data.contact_email else user.email
    contact_phone = data.contact_phone or user.phone
    contact_hours = data.contact_hours or user.contact_hours
    if not contact_phone:
        raise HTTPException(status_code=422, detail="Please add a contact phone number")
    if not contact_hours:
        raise HTTPException(status_code=422, detail="Please say when we can reach you")

    department_id = data.department_id
    if department_id is not None:
        problem = validate_department(db, department_id)
        if problem:
            raise HTTPException(status_code=422, detail=problem)
    elif user.department_id is not None and validate_department(db, user.department_id) is None:
        department_id = user.department_id  # profile default, as long as it is still active

    problem = validate_classification(db, data.category, data.subcategory)
    if problem:
        raise HTTPException(status_code=422, detail=problem)

    now = datetime.now(timezone.utc)
    calendar = sla_service.load_calendar(db)
    ticket = Ticket(
        ticket_type=data.ticket_type,
        title=data.title,
        description=data.description,
        status="new",
        category=data.category,
        subcategory=data.subcategory,
        department_id=department_id,
        contact_name=contact_name,
        contact_email=contact_email,
        contact_phone=contact_phone,
        contact_hours=contact_hours,
        requester_id=user.id,
    )
    db.add(ticket)
    db.flush()  # assigns the id and the ticket number
    sla_service.start_sla(ticket, calendar, now)
    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id, changed_by_id=user.id, from_status=None, to_status="new"
        )
    )
    if data.save_to_profile:
        user.phone = contact_phone
        user.contact_hours = contact_hours
        user.department_id = department_id
    record_ticket_events(db, ticket, ["ticket.created"])
    db.commit()
    db.refresh(ticket)
    background_tasks.add_task(run_triage, ticket.id)
    return to_out(ticket, calendar, now)


@router.get("", response_model=TicketPage)
def list_tickets(
    status_filter: TicketStatus | None = Query(None, alias="status"),
    priority: TicketPriority | None = None,
    category: str | None = Query(None, max_length=50),
    assignee_id: int | None = None,
    department_id: int | None = None,
    group_id: int | None = None,
    ticket_type: TicketType | None = None,
    overdue: bool = False,
    view: TicketView | None = None,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    now = datetime.now(timezone.utc)
    conditions = []
    if user.role == "user":
        conditions.append(Ticket.requester_id == user.id)
    if status_filter:
        conditions.append(Ticket.status == status_filter)
    if priority:
        conditions.append(Ticket.priority == priority)
    if category:
        conditions.append(Ticket.category == category)
    if assignee_id is not None:
        conditions.append(Ticket.assignee_id == assignee_id)
    if department_id is not None:
        conditions.append(Ticket.department_id == department_id)
    if group_id is not None:
        conditions.append(Ticket.group_id == group_id)
    if ticket_type:
        conditions.append(Ticket.ticket_type == ticket_type)
    if overdue:
        conditions.extend(
            [
                Ticket.status.not_in(CLOSED_STATUSES),
                Ticket.status != "pending",
                Ticket.sla_paused_at.is_(None),
                Ticket.sla_due_at.is_not(None),
                Ticket.sla_due_at < now,
            ]
        )
    if view:
        conditions.extend(view_conditions(db, view, user, now))
    if q and q.strip():
        term = _like(q.strip())
        conditions.append(
            or_(
                Ticket.number.ilike(f"{term}%", escape="\\"),
                Ticket.title.ilike(f"%{term}%", escape="\\"),
            )
        )

    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions))
    tickets = db.scalars(
        select(Ticket)
        .where(*conditions)
        .options(
            joinedload(Ticket.requester),
            joinedload(Ticket.assignee),
            joinedload(Ticket.department),
            joinedload(Ticket.group),
        )
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    calendar = sla_service.load_calendar(db)
    return TicketPage(
        items=[to_out(t, calendar, now) for t in tickets],
        total=total or 0,
        page=page,
        page_size=page_size,
    )


@router.get("/{ticket_id}", response_model=TicketDetail)
def get_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = get_ticket_or_404(db, ticket_id, user)
    detail = TicketDetail.model_validate(ticket)
    if user.role == "user":
        # Internal notes are for staff only
        detail.comments = [c for c in detail.comments if not c.is_internal]
    detail.comments.sort(key=lambda c: (c.created_at, c.id))
    history = db.scalars(
        select(TicketStatusHistory)
        .where(TicketStatusHistory.ticket_id == ticket.id)
        .order_by(TicketStatusHistory.id)
    ).all()
    detail.status_history = [StatusChangeOut.model_validate(h) for h in history]
    calendar = sla_service.load_calendar(db)
    detail.sla = SlaInfo(**sla_service.sla_info(ticket, calendar, datetime.now(timezone.utc)))
    return detail


@router.patch("/{ticket_id}", response_model=TicketOut)
def update_ticket(
    ticket_id: int,
    data: TicketUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_role(*STAFF_ROLES)),
):
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")

    now = datetime.now(timezone.utc)
    calendar = sla_service.load_calendar(db)
    old_status = ticket.status
    old_resolved_at = ticket.resolved_at

    changes = data.model_dump(exclude_unset=True)
    # status and priority can't be emptied; ignore explicit nulls
    for field in ("status", "priority"):
        if field in changes and changes[field] is None:
            del changes[field]

    if changes.get("assignee_id") is not None:
        assignee = db.get(User, changes["assignee_id"])
        if assignee is None or not assignee.is_active or assignee.role not in STAFF_ROLES:
            raise HTTPException(
                status_code=400, detail="Assignee must be an existing agent or admin"
            )

    group_id = changes.get("group_id")
    if group_id is not None and db.get(AssignmentGroup, group_id) is None:
        raise HTTPException(status_code=422, detail="That assignment group does not exist")

    problem = validate_department(db, changes.get("department_id"))
    if problem:
        raise HTTPException(status_code=422, detail=problem)

    # Changing the category drops an old subcategory unless a new one comes with it
    if "category" in changes or "subcategory" in changes:
        category = changes.get("category", ticket.category)
        if "subcategory" not in changes and category != ticket.category:
            changes["subcategory"] = None
        subcategory = changes.get("subcategory", ticket.subcategory)
        if category is None:
            subcategory = None
            changes["subcategory"] = None
        problem = validate_classification(db, category, subcategory)
        if problem:
            raise HTTPException(status_code=422, detail=problem)

    # A resolved or closed ticket must say how it was resolved. Reopening clears it
    final_status = changes.get("status", ticket.status)
    if final_status in CLOSED_STATUSES:
        if changes.get("resolution_code", ticket.resolution_code) is None:
            raise HTTPException(
                status_code=422,
                detail="Choose a resolution before resolving or closing a ticket",
            )
    elif changes.get("resolution_code") is not None or changes.get("resolution_note") is not None:
        raise HTTPException(
            status_code=422,
            detail="A resolution can only be set when the ticket is resolved or closed",
        )
    else:
        changes["resolution_code"] = None
        changes["resolution_note"] = None

    new_status = changes.get("status")
    if new_status is not None and new_status != ticket.status:
        db.add(
            TicketStatusHistory(
                ticket_id=ticket.id,
                changed_by_id=user.id,
                from_status=ticket.status,
                to_status=new_status,
            )
        )
        if new_status in CLOSED_STATUSES:
            if ticket.resolved_at is None:
                ticket.resolved_at = now
        else:
            ticket.resolved_at = None  # reopened
        sla_service.apply_status_change(
            ticket, old_status, new_status, calendar, now, old_resolved_at
        )

    before = {field: getattr(ticket, field) for field in changes}
    for field, value in changes.items():
        setattr(ticket, field, value)
    if "priority" in changes and before["priority"] != ticket.priority:
        sla_service.retarget(db, ticket, calendar, now)

    diff = {
        field: {"from": before[field], "to": getattr(ticket, field)}
        for field in changes
        if before[field] != getattr(ticket, field)
    }
    if diff:
        db.flush()
        db.refresh(ticket)
        events = ["ticket.updated"]
        if "status" in diff and ticket.status == "resolved":
            events.append("ticket.resolved")
        if "priority" in diff and ticket.priority == "urgent":
            events.append("ticket.urgent")
        shared = {field: value for field, value in diff.items() if field in EVENT_FIELDS}
        record_ticket_events(db, ticket, events, shared)

    db.commit()
    db.refresh(ticket)
    return to_out(ticket, calendar, now)


@router.post("/{ticket_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    ticket_id: int,
    data: CommentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = get_ticket_or_404(db, ticket_id, user)
    if data.internal and user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Only staff can add internal notes")
    comment = Comment(
        ticket_id=ticket.id, author_id=user.id, body=data.body, is_internal=data.internal
    )
    db.add(comment)
    db.flush()  # assigns the comment id
    record_comment_event(db, ticket, comment, user)
    db.commit()
    db.refresh(comment)
    return comment


@router.post("/{ticket_id}/resolve-by-me", response_model=TicketOut)
def resolve_by_requester(
    ticket_id: int,
    data: SelfResolveIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The requester says they fixed the problem themselves. Staff can reopen it."""
    ticket = db.get(Ticket, ticket_id, with_for_update=True)  # lock, so a double click runs once
    if ticket is None or ticket.requester_id != user.id:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if ticket.status in CLOSED_STATUSES:
        raise HTTPException(status_code=409, detail="This ticket is already resolved")

    now = datetime.now(timezone.utc)
    calendar = sla_service.load_calendar(db)
    previous = ticket.status
    ticket.status = "resolved"
    ticket.resolved_at = now
    ticket.resolution_code = "resolved_by_user"
    ticket.resolution_note = data.note
    sla_service.apply_status_change(ticket, previous, "resolved", calendar, now)
    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id, changed_by_id=user.id, from_status=previous, to_status="resolved"
        )
    )
    text = "Resolved by requester." + (f" {data.note}" if data.note else "")
    db.add(Comment(ticket_id=ticket.id, author_id=user.id, body=text, is_internal=False))
    db.flush()
    db.refresh(ticket)
    record_ticket_events(
        db,
        ticket,
        ["ticket.updated", "ticket.resolved", "ticket.self_resolved"],
        {
            "status": {"from": previous, "to": "resolved"},
            "resolution_code": {"from": None, "to": "resolved_by_user"},
        },
        skip_email={"ticket.resolved"},  # the requester already knows, so only staff are emailed
        email_extra={"note": (data.note or "")[:EXCERPT_CHARS]},
    )
    db.commit()
    db.refresh(ticket)
    return to_out(ticket, calendar, now)


@router.post("/{ticket_id}/escalate", response_model=TicketOut)
def escalate_ticket(
    ticket_id: int,
    data: EscalateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_role(*STAFF_ROLES)),
):
    ticket = db.get(Ticket, ticket_id, with_for_update=True)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    if ticket.status in CLOSED_STATUSES:
        raise HTTPException(
            status_code=409, detail="Resolved or closed tickets cannot be escalated"
        )
    if ticket.escalation_level >= MAX_ESCALATION_LEVEL:
        raise HTTPException(
            status_code=409, detail="This ticket is already at the highest escalation level"
        )

    now = datetime.now(timezone.utc)
    calendar = sla_service.load_calendar(db)
    previous = ticket.escalation_level
    ticket.escalation_level = previous + 1
    ticket.escalated_at = now
    # The reason is saved as an internal note, so requesters never see it
    db.add(
        Comment(
            ticket_id=ticket.id,
            author_id=user.id,
            body=f"Escalated to level {ticket.escalation_level}: {data.reason}",
            is_internal=True,
        )
    )
    db.flush()
    db.refresh(ticket)
    record_ticket_events(
        db,
        ticket,
        ["ticket.escalated"],
        {"escalation_level": {"from": previous, "to": ticket.escalation_level}},
        email_extra={
            "escalation": {"level": ticket.escalation_level, "reason": data.reason[:EXCERPT_CHARS]}
        },
    )
    db.commit()
    db.refresh(ticket)
    return to_out(ticket, calendar, now)


@router.get("/{ticket_id}/similar", response_model=list[SimilarTicket])
def similar_tickets(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_role("agent", "admin")),
):
    """Staff only: old tickets can hold other people's details."""
    return similar_resolved(db, get_ticket_or_404(db, ticket_id, user))
