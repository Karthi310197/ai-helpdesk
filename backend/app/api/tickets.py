from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_role
from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import check_rate_limit
from app.models import Comment, Ticket, TicketStatusHistory, User
from app.schemas.ticket import (
    CommentCreate,
    CommentOut,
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
from app.services.outbox_service import record_ticket_events
from app.services.taxonomy_service import validate_classification, validate_department
from app.services.triage_service import run_triage

router = APIRouter(prefix="/tickets", tags=["tickets"])

STAFF_ROLES = ("agent", "admin")
CLOSED_STATUSES = ("resolved", "closed")
# Only these changes are copied into webhook payloads. Notes can hold sensitive details
EVENT_FIELDS = {
    "status",
    "priority",
    "category",
    "subcategory",
    "assignee_id",
    "department_id",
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
    return ticket


@router.get("", response_model=TicketPage)
def list_tickets(
    status_filter: TicketStatus | None = Query(None, alias="status"),
    priority: TicketPriority | None = None,
    category: str | None = Query(None, max_length=50),
    assignee_id: int | None = None,
    department_id: int | None = None,
    ticket_type: TicketType | None = None,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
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
    if ticket_type:
        conditions.append(Ticket.ticket_type == ticket_type)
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
        )
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()

    return TicketPage(
        items=[TicketOut.model_validate(t) for t in tickets],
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
    detail.comments.sort(key=lambda c: (c.created_at, c.id))
    history = db.scalars(
        select(TicketStatusHistory)
        .where(TicketStatusHistory.ticket_id == ticket.id)
        .order_by(TicketStatusHistory.id)
    ).all()
    detail.status_history = [StatusChangeOut.model_validate(h) for h in history]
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

    changes = data.model_dump(exclude_unset=True)
    # status and priority can't be emptied; ignore explicit nulls
    for field in ("status", "priority"):
        if field in changes and changes[field] is None:
            del changes[field]

    if changes.get("assignee_id") is not None:
        assignee = db.get(User, changes["assignee_id"])
        if assignee is None or assignee.role not in STAFF_ROLES:
            raise HTTPException(
                status_code=400, detail="Assignee must be an existing agent or admin"
            )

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
                ticket.resolved_at = datetime.now(timezone.utc)
        else:
            ticket.resolved_at = None  # reopened

    before = {field: getattr(ticket, field) for field in changes}
    for field, value in changes.items():
        setattr(ticket, field, value)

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
    return ticket


@router.post("/{ticket_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(
    ticket_id: int,
    data: CommentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = get_ticket_or_404(db, ticket_id, user)
    comment = Comment(ticket_id=ticket.id, author_id=user.id, body=data.body)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment
