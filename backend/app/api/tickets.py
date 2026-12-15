from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload
from app.services.triage_service import run_triage
from app.api.deps import get_current_user, require_role
from app.core.db import get_db
from app.services.outbox_service import record_ticket_events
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
    TicketUpdate,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])

STAFF_ROLES = ("agent", "admin")
CLOSED_STATUSES = ("resolved", "closed")


def get_ticket_or_404(db: Session, ticket_id: int, user: User) -> Ticket:
    """Regular users only 'see' their own tickets; others look like they don't exist."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or (user.role == "user" and ticket.requester_id != user.id):
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


@router.post("", response_model=TicketOut, status_code=201)
def create_ticket(
    data: TicketCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = Ticket(
        title=data.title,
        description=data.description,
        status="new",
        requester_id=user.id,
    )
    db.add(ticket)
    db.flush()  # assigns ticket.id so the history row can reference it
    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            changed_by_id=user.id,
            from_status=None,
            to_status="new",
        )
    )
    record_ticket_events(db, ticket, ["ticket.created"])
    db.commit()
    db.commit()
    db.refresh(ticket)
    background_tasks.add_task(run_triage, ticket.id) 
    return ticket


@router.get("", response_model=TicketPage)
def list_tickets(
    status_filter: TicketStatus | None = Query(None, alias="status"),
    priority: TicketPriority | None = None,
    category: str | None = None,
    assignee_id: int | None = None,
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

    total = db.scalar(select(func.count()).select_from(Ticket).where(*conditions))
    tickets = db.scalars(
        select(Ticket)
        .where(*conditions)
        .options(joinedload(Ticket.requester), joinedload(Ticket.assignee))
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
        record_ticket_events(db, ticket, events, diff)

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
