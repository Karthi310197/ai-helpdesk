from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_role
from app.core.db import get_db
from app.models import Interaction, Ticket, TicketStatusHistory, User
from app.schemas.interaction import (
    InteractionCreate,
    InteractionOut,
    InteractionPage,
    InteractionStatus,
    LinkIn,
    ResolveIn,
)
from app.services import sla_service
from app.services.outbox_service import record_ticket_events
from app.services.triage_service import run_triage

router = APIRouter(prefix="/interactions", tags=["interactions"])

staff = require_role("agent", "admin")


def get_open_interaction(db: Session, interaction_id: int, user: User) -> Interaction:
    """Lock the row, so two clicks cannot create two tickets for one call."""
    interaction = db.get(Interaction, interaction_id, with_for_update=True)
    # An agent works on the interactions they logged; others look like they don't exist
    if interaction is None or (user.role != "admin" and interaction.logged_by_id != user.id):
        raise HTTPException(status_code=404, detail="Interaction not found")
    if interaction.status != "open":
        raise HTTPException(status_code=409, detail="This interaction has already been handled")
    return interaction


def save(db: Session, interaction: Interaction) -> InteractionOut:
    db.commit()
    db.refresh(interaction)
    return InteractionOut.model_validate(interaction)


@router.get("", response_model=InteractionPage)
def list_interactions(
    status: InteractionStatus | None = None,
    ticket_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    conditions = []
    if ticket_id is not None:
        # Anyone working on a ticket needs to see every contact about it
        conditions.append(Interaction.ticket_id == ticket_id)
    elif user.role != "admin":
        conditions.append(Interaction.logged_by_id == user.id)
    if status:
        conditions.append(Interaction.status == status)
    total = db.scalar(select(func.count()).select_from(Interaction).where(*conditions))
    items = db.scalars(
        select(Interaction)
        .where(*conditions)
        .options(
            joinedload(Interaction.caller),
            joinedload(Interaction.logged_by),
            joinedload(Interaction.ticket),
        )
        .order_by(Interaction.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return InteractionPage(
        items=[InteractionOut.model_validate(i) for i in items], total=total or 0
    )


@router.post("", response_model=InteractionOut, status_code=201)
def log_interaction(
    data: InteractionCreate, db: Session = Depends(get_db), user: User = Depends(staff)
):
    caller = db.get(User, data.caller_id)
    if caller is None or not caller.is_active or caller.role == "system":
        raise HTTPException(status_code=422, detail="Choose an existing user as the caller")
    interaction = Interaction(**data.model_dump(), logged_by_id=user.id)
    db.add(interaction)
    return save(db, interaction)


@router.post("/{interaction_id}/create-incident", response_model=InteractionOut)
def create_incident(
    interaction_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    interaction = get_open_interaction(db, interaction_id, user)
    caller = interaction.caller
    now = datetime.now(timezone.utc)
    # The caller is the requester, so they can follow the ticket. The logger takes it on
    ticket = Ticket(
        ticket_type="incident",
        title=interaction.subject,
        description=interaction.details,
        status="new",
        requester_id=caller.id,
        assignee_id=user.id,
        department_id=caller.department_id,
        contact_name=caller.name,
        contact_email=caller.email,
        contact_phone=caller.phone,
        contact_hours=caller.contact_hours,
    )
    db.add(ticket)
    db.flush()
    sla_service.start_sla(ticket, sla_service.load_calendar(db), now)
    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id, changed_by_id=user.id, from_status=None, to_status="new"
        )
    )
    interaction.ticket_id = ticket.id
    interaction.status = "linked"
    record_ticket_events(db, ticket, ["ticket.created"])
    result = save(db, interaction)
    background_tasks.add_task(run_triage, ticket.id)
    return result


@router.post("/{interaction_id}/link", response_model=InteractionOut)
def link_ticket(
    interaction_id: int,
    data: LinkIn,
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    interaction = get_open_interaction(db, interaction_id, user)
    ticket = db.scalar(select(Ticket).where(Ticket.number == data.ticket_number.upper()))
    if ticket is None:
        raise HTTPException(status_code=404, detail="No ticket has that number")
    interaction.ticket_id = ticket.id
    interaction.status = "linked"
    return save(db, interaction)


@router.post("/{interaction_id}/resolve", response_model=InteractionOut)
def resolve_interaction(
    interaction_id: int,
    data: ResolveIn,
    db: Session = Depends(get_db),
    user: User = Depends(staff),
):
    interaction = get_open_interaction(db, interaction_id, user)
    interaction.status = "resolved"
    interaction.resolution_note = data.note
    return save(db, interaction)
