import time

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import User
from app.services import analytics_service
from app.services.embedding_service import EmbeddingUnavailable

router = APIRouter(prefix="/analytics", tags=["analytics"])

# The gap report embeds up to 100 tickets, so allow it once every few seconds per person.
GAP_COOLDOWN_SECONDS = 10
_last_gap_run: dict[int, float] = {}


@router.get("/summary")
def summary(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(require_role("agent", "admin")),
):
    # An agent's figures cover only the tickets assigned to them. Admins see everything
    assignee_id = None if user.role == "admin" else user.id
    return analytics_service.build_summary(db, days, assignee_id=assignee_id)


@router.get("/knowledge-gaps")
def knowledge_gaps(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    user: User = Depends(require_role("admin")),
):
    now = time.monotonic()
    last = _last_gap_run.get(user.id)
    if last is not None and now - last < GAP_COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail="Please wait a few seconds and try again.")
    _last_gap_run[user.id] = now
    try:
        return analytics_service.find_knowledge_gaps(db, days)
    except EmbeddingUnavailable:
        raise HTTPException(status_code=503, detail="Search is unavailable right now.")
