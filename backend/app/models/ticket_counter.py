from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

# Problem and change records will use the same counters later
TYPE_PREFIXES = {
    "incident": "INC",
    "request": "REQ",
    "problem": "PRB",
    "change": "CHG",
    "interaction": "INT",
}


class TicketCounter(Base):
    """One row per record type: the last number handed out."""

    __tablename__ = "ticket_counters"

    ticket_type: Mapped[str] = mapped_column(String(20), primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


def next_ticket_number(connection, ticket_type: str) -> str:
    """Take the next number for a type, for example INC0000012.

    One atomic statement. The counter row stays locked until the surrounding transaction
    ends, so two tickets can never share a number, and a rolled-back ticket leaves no gap.
    The cost is that creating tickets of the same type is serialized, which is fine at this scale.
    """
    table = TicketCounter.__table__
    statement = (
        pg_insert(table)
        .values(ticket_type=ticket_type, last_value=1)
        .on_conflict_do_update(
            index_elements=[table.c.ticket_type],
            set_={"last_value": table.c.last_value + 1},
        )
        .returning(table.c.last_value)
    )
    value = connection.execute(statement).scalar_one()
    return f"{TYPE_PREFIXES[ticket_type]}{value:07d}"
