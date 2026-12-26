from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Text, event, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.ticket_counter import next_ticket_number

if TYPE_CHECKING:
    from app.models.ticket import Ticket
    from app.models.user import User


class Interaction(Base):
    """One contact from a user (a call, an email, a visit), logged by staff."""

    __tablename__ = "interactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), unique=True, index=True)  # e.g. INT0000001
    channel: Mapped[str] = mapped_column(String(20))
    # open -> resolved (fixed on first contact) or linked (to a ticket)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    subject: Mapped[str] = mapped_column(String(200))
    details: Mapped[str] = mapped_column(Text)
    resolution_note: Mapped[str | None] = mapped_column(Text)
    caller_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    logged_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    ticket_id: Mapped[int | None] = mapped_column(
        ForeignKey("tickets.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    caller: Mapped["User"] = relationship(foreign_keys=[caller_id])
    logged_by: Mapped["User"] = relationship(foreign_keys=[logged_by_id])
    ticket: Mapped["Ticket | None"] = relationship()


@event.listens_for(Interaction, "before_insert")
def _assign_number(mapper, connection, target):
    if target.number is None:
        target.number = next_ticket_number(connection, "interaction")
