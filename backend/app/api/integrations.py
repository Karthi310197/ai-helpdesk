from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import OutboxEvent, User

router = APIRouter(prefix="/integrations", tags=["integrations"])


@router.get("/outbox")
def outbox_summary(
    db: Session = Depends(get_db), _: User = Depends(require_role("admin"))
):
    counts = {
        status: count
        for status, count in db.execute(
            select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status)
        )
    }
    failed = db.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.status == "failed")
        .order_by(OutboxEvent.id.desc())
        .limit(20)
    ).all()
    return {
        "counts": counts,
        "failed": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "channel": e.channel,
                "retry_count": e.retry_count,
                "last_error": e.last_error,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in failed
        ],
    }


@router.post("/outbox/{event_id}/retry")
def retry_event(
    event_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))
):
    event = db.get(OutboxEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if event.status != "failed":
        raise HTTPException(status_code=409, detail="Only failed events can be retried")
    event.status = "pending"
    event.retry_count = 0
    event.last_error = None
    event.next_attempt_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "queued"}