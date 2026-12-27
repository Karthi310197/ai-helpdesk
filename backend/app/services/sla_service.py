import logging
import secrets
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.business_calendar import BusinessCalendar
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import BusinessHoliday, Comment, Ticket, TicketStatusHistory, User
from app.services.outbox_service import record_ticket_events

logger = logging.getLogger(__name__)

CLOSED = ("resolved", "closed")
MAX_ESCALATION_LEVEL = 2
SYSTEM_EMAIL = "sla-monitor@system.invalid"
CHECK_BATCH = 1000


def load_calendar(db: Session) -> BusinessCalendar:
    holidays = list(db.scalars(select(BusinessHoliday.day)))
    return BusinessCalendar.from_settings(settings, holidays)


def target_days() -> dict[str, float]:
    return {
        "urgent": settings.sla_urgent_days,
        "high": settings.sla_high_days,
        "medium": settings.sla_business_days,
        "low": settings.sla_low_days,
    }


def target_minutes(calendar: BusinessCalendar, priority: str | None = "medium") -> int:
    days = target_days()
    return round(days.get(priority or "medium", days["medium"]) * calendar.day_minutes)


def format_due(calendar: BusinessCalendar, due: datetime) -> str:
    return due.astimezone(calendar.tz).strftime("%a %d %b %H:%M %Z")


# --- the clock -----------------------------------------------------------------


def start_sla(ticket, calendar: BusinessCalendar, started_at: datetime) -> None:
    minutes = target_minutes(calendar, ticket.priority)
    ticket.sla_target_minutes = minutes
    ticket.sla_due_at = calendar.add_business_minutes(started_at, minutes)


def _shift(calendar: BusinessCalendar, due: datetime, paused_from: datetime, now: datetime):
    """Move the due date out by the business time between two moments."""
    minutes = calendar.business_minutes_between(paused_from, now)
    return calendar.add_business_minutes(due, minutes) if minutes > 0 else due


def apply_status_change(
    ticket,
    old_status: str,
    new_status: str,
    calendar: BusinessCalendar,
    now: datetime,
    previous_resolved_at: datetime | None = None,
) -> None:
    """Keep the clock right when the status changes. Call it before resolved_at is cleared."""
    if ticket.sla_due_at is None or old_status == new_status:
        return
    # Time spent waiting for the requester does not count
    if old_status == "pending" and ticket.sla_paused_at is not None:
        ticket.sla_due_at = _shift(calendar, ticket.sla_due_at, ticket.sla_paused_at, now)
        ticket.sla_paused_at = None
    # Time spent resolved or closed does not count if the ticket is reopened
    if old_status in CLOSED and new_status not in CLOSED and previous_resolved_at is not None:
        ticket.sla_due_at = _shift(calendar, ticket.sla_due_at, previous_resolved_at, now)
    if new_status == "pending":
        ticket.sla_paused_at = now


def rebuild_due(created_at: datetime, minutes: int, history, calendar: BusinessCalendar):
    """Recompute (due_at, paused_since) from scratch. `history` is a list of
    (from_status, to_status, changed_at). Gives the same answer as the live clock."""
    due = calendar.add_business_minutes(created_at, minutes)
    pending_since = None
    closed_since = None
    for old, new, at in history:
        if old == "pending" and pending_since is not None:
            due = _shift(calendar, due, pending_since, at)
            pending_since = None
        if old in CLOSED and new not in CLOSED and closed_since is not None:
            due = _shift(calendar, due, closed_since, at)
            closed_since = None
        if new == "pending":
            pending_since = at
        if new in CLOSED and closed_since is None:
            closed_since = at
    return due, pending_since


def sla_state(ticket, calendar: BusinessCalendar, now: datetime) -> str:
    """none | on_track | at_risk | breached | paused | met | missed"""
    if ticket.sla_due_at is None:
        return "none"
    if ticket.status in CLOSED:
        if ticket.resolved_at is None:
            return "none"
        return "met" if ticket.resolved_at <= ticket.sla_due_at else "missed"
    if ticket.status == "pending" or ticket.sla_paused_at is not None:
        return "paused"
    if now > ticket.sla_due_at:
        return "breached"
    remaining = calendar.business_minutes_between(now, ticket.sla_due_at)
    if remaining <= settings.sla_warn_fraction * (ticket.sla_target_minutes or 0):
        return "at_risk"
    return "on_track"


def sla_info(ticket, calendar: BusinessCalendar, now: datetime) -> dict:
    state = sla_state(ticket, calendar, now)
    remaining = None
    if state in ("on_track", "at_risk"):
        remaining = int(calendar.business_minutes_between(now, ticket.sla_due_at))
    return {
        "state": state,
        "due_at": ticket.sla_due_at,
        "target_minutes": ticket.sla_target_minutes,
        "remaining_minutes": remaining,
        "business_timezone": calendar.timezone_name,
    }


def initialise_from_history(ticket, history, calendar: BusinessCalendar, now: datetime) -> None:
    """Give an existing ticket its clock. Tickets already overdue are marked as alerted,
    so switching the monitor on does not send a flood of old warnings."""
    minutes = ticket.sla_target_minutes or target_minutes(calendar, ticket.priority)
    ticket.sla_target_minutes = minutes
    ticket.sla_due_at, paused_since = rebuild_due(ticket.created_at, minutes, history, calendar)
    ticket.sla_paused_at = paused_since if ticket.status == "pending" else None
    state = sla_state(ticket, calendar, now)
    if state == "breached":
        ticket.sla_warned_at = ticket.sla_warned_at or now
        ticket.sla_breached_at = ticket.sla_breached_at or now
    elif state == "at_risk":
        ticket.sla_warned_at = ticket.sla_warned_at or now


def retarget(db: Session, ticket, calendar: BusinessCalendar, now: datetime) -> None:
    """The priority changed: work out the due time again, counted from when the ticket was
    raised, keeping the time it spent paused. Finished tickets keep the result they had."""
    if ticket.sla_due_at is None or ticket.status in CLOSED:
        return
    db.flush()  # so a status change made in the same request is part of the history
    history = db.execute(
        select(
            TicketStatusHistory.from_status,
            TicketStatusHistory.to_status,
            TicketStatusHistory.created_at,
        )
        .where(TicketStatusHistory.ticket_id == ticket.id)
        .order_by(TicketStatusHistory.id)
    ).all()
    minutes = target_minutes(calendar, ticket.priority)
    ticket.sla_target_minutes = minutes
    ticket.sla_due_at, paused_since = rebuild_due(
        ticket.created_at, minutes, [tuple(row) for row in history], calendar
    )
    ticket.sla_paused_at = paused_since if ticket.status == "pending" else None
    # A later due time means the warnings have to be earned again
    state = sla_state(ticket, calendar, now)
    if state == "on_track":
        ticket.sla_warned_at = None
    if state in ("on_track", "at_risk"):
        ticket.sla_breached_at = None


# --- the monitor ---------------------------------------------------------------


def system_user(db: Session) -> User:
    """The account that writes automatic internal notes. It cannot log in."""
    user = db.scalar(select(User).where(User.email == SYSTEM_EMAIL))
    if user is None:
        user = User(
            name="SLA Monitor",
            email=SYSTEM_EMAIL,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            role="system",
        )
        db.add(user)
        db.flush()
    return user


def _check_one(db: Session, ticket_id: int, now: datetime) -> dict[str, int]:
    outcome = {"warned": 0, "breached": 0, "escalated": 0}
    ticket = db.get(Ticket, ticket_id, with_for_update=True)
    if (
        ticket is None
        or ticket.status in CLOSED
        or ticket.status == "pending"
        or ticket.sla_due_at is None
        or ticket.sla_paused_at is not None
        or ticket.sla_breached_at is not None
    ):
        return outcome

    calendar = load_calendar(db)
    due_text = format_due(calendar, ticket.sla_due_at)

    if now > ticket.sla_due_at:
        ticket.sla_breached_at = now
        if ticket.sla_warned_at is None:
            ticket.sla_warned_at = now
        outcome["breached"] = 1
        escalated_to = None
        if settings.sla_auto_escalate and ticket.escalation_level < MAX_ESCALATION_LEVEL:
            previous = ticket.escalation_level
            ticket.escalation_level = previous + 1
            ticket.escalated_at = now
            reason = f"SLA breached (due {due_text})"
            db.add(
                Comment(
                    ticket_id=ticket.id,
                    author_id=system_user(db).id,
                    body=f"Escalated to level {ticket.escalation_level}: {reason}",
                    is_internal=True,
                )
            )
            db.flush()
            record_ticket_events(
                db,
                ticket,
                ["ticket.escalated"],
                {
                    "escalation_level": {
                        "from": previous,
                        "to": ticket.escalation_level,
                        "by": "sla",
                    }
                },
                email_extra={"escalation": {"level": ticket.escalation_level, "reason": reason}},
            )
            escalated_to = ticket.escalation_level
            outcome["escalated"] = 1
        record_ticket_events(
            db,
            ticket,
            ["ticket.sla_breached"],
            {"sla": {"due_at": ticket.sla_due_at.isoformat()}},
            email_extra={"sla": {"due": due_text, "escalated_to_level": escalated_to}},
        )
        return outcome

    if ticket.sla_warned_at is None:
        remaining = calendar.business_minutes_between(now, ticket.sla_due_at)
        if remaining <= settings.sla_warn_fraction * (ticket.sla_target_minutes or 0):
            ticket.sla_warned_at = now
            record_ticket_events(
                db,
                ticket,
                ["ticket.sla_warning"],
                {"sla": {"due_at": ticket.sla_due_at.isoformat()}},
                email_extra={"sla": {"due": due_text}},
            )
            outcome["warned"] = 1
    return outcome


def run_sla_check(
    session_factory: sessionmaker = SessionLocal, now: datetime | None = None
) -> dict[str, int]:
    """Warn about tickets near their due time and escalate the ones past it.
    Each ticket is handled in its own transaction, so one failure cannot block the rest."""
    now = now or datetime.now(timezone.utc)
    counts = {"warned": 0, "breached": 0, "escalated": 0}
    with session_factory() as db:
        ids = list(
            db.scalars(
                select(Ticket.id)
                .where(
                    Ticket.status.not_in(CLOSED),
                    Ticket.status != "pending",
                    Ticket.sla_due_at.is_not(None),
                    Ticket.sla_paused_at.is_(None),
                    Ticket.sla_breached_at.is_(None),
                )
                .order_by(Ticket.sla_due_at)
                .limit(CHECK_BATCH)
            )
        )
    for ticket_id in ids:
        try:
            with session_factory() as db:
                outcome = _check_one(db, ticket_id, now)
                db.commit()
        except Exception:
            logger.exception("SLA check failed for ticket id %s", ticket_id)
            continue
        for key, value in outcome.items():
            counts[key] += value
    return counts
