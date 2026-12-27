"""Find old resolved tickets that look like the one being worked on."""

from sqlalchemy import Text, case, cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.models import Ticket

LANGUAGE = "english"
LIMIT = 5
SAME_CATEGORY_BONUS = 0.1


def similar_resolved(db: Session, ticket: Ticket) -> list[Ticket]:
    """Postgres full-text search: any word of this ticket's title, best matches first.
    Titles of old tickets count most, then what they described and how they were fixed."""
    # plainto_tsquery asks for every word; swapping & for | asks for any of them
    every_word = cast(func.plainto_tsquery(LANGUAGE, ticket.title), Text)
    any_word = cast(func.replace(every_word, "&", "|"), TSQUERY)

    def weighted(column, weight):
        return func.setweight(func.to_tsvector(LANGUAGE, func.coalesce(column, "")), weight)

    document = (
        weighted(Ticket.title, "A")
        .op("||")(weighted(Ticket.description, "B"))
        .op("||")(weighted(Ticket.resolution_note, "B"))
    )
    score = func.ts_rank(document, any_word) + case(
        (Ticket.category == ticket.category, SAME_CATEGORY_BONUS), else_=0
    )
    return list(
        db.scalars(
            select(Ticket)
            .where(
                Ticket.id != ticket.id,
                Ticket.status.in_(("resolved", "closed")),
                document.op("@@")(any_word),
            )
            .order_by(score.desc(), Ticket.resolved_at.desc())
            .limit(LIMIT)
        )
    )
