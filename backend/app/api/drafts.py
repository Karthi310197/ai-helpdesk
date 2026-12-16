import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.config import settings
from app.core.db import get_db
from app.models import Ticket, User
from app.schemas.draft import DraftOut
from app.services.draft_service import build_draft

router = APIRouter(prefix="/tickets", tags=["drafts"])

# Simple per-agent limit (in memory; fine for one server). Each draft can cost a model call.
_recent_requests: dict[int, list[float]] = {}


def _check_rate_limit(user_id: int) -> None:
    now = time.monotonic()
    window = [t for t in _recent_requests.get(user_id, []) if now - t < 60]
    if len(window) >= settings.draft_rate_limit_per_minute:
        _recent_requests[user_id] = window
        raise HTTPException(status_code=429, detail="Too many drafts. Please wait a minute.")
    window.append(now)
    _recent_requests[user_id] = window


@router.post("/{ticket_id}/draft-reply", response_model=DraftOut)
def draft_reply(
    ticket_id: int,
    db: Session = Depends(get_db),
    agent: User = Depends(require_role("agent", "admin")),
):
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    _check_rate_limit(agent.id)
    return build_draft(db, ticket, agent)
