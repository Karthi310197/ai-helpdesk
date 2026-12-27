from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.config import settings
from app.core.db import get_db
from app.models import BusinessHoliday, User
from app.services import sla_service

router = APIRouter(prefix="/sla", tags=["sla"])


class HolidayIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    day: date
    name: str = Field(min_length=1, max_length=100)


@router.get("/calendar")
def calendar_info(db: Session = Depends(get_db), _: User = Depends(require_role("agent", "admin"))):
    calendar = sla_service.load_calendar(db)
    holidays = db.scalars(select(BusinessHoliday).order_by(BusinessHoliday.day)).all()
    return {
        "timezone": calendar.timezone_name,
        "business_start": settings.business_start,
        "business_end": settings.business_end,
        "business_days": settings.business_days,
        "business_day_minutes": calendar.day_minutes,
        "sla_business_days": settings.sla_business_days,
        "target_minutes": sla_service.target_minutes(calendar),
        "targets": {
            priority: sla_service.target_minutes(calendar, priority)
            for priority in sla_service.target_days()
        },
        "warn_fraction": settings.sla_warn_fraction,
        "auto_escalate": settings.sla_auto_escalate,
        "holidays": [{"id": h.id, "day": h.day.isoformat(), "name": h.name} for h in holidays],
    }


@router.post("/holidays", status_code=201)
def add_holiday(
    data: HolidayIn, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))
):
    """New holidays apply to tickets created from now on. Run scripts.backfill_sla
    with --rebuild-open to recalculate tickets that are already open."""
    if not 2000 <= data.day.year <= 2100:
        raise HTTPException(status_code=422, detail="Choose a date between 2000 and 2100")
    if db.scalar(select(BusinessHoliday).where(BusinessHoliday.day == data.day)):
        raise HTTPException(status_code=409, detail="That date is already a holiday")
    holiday = BusinessHoliday(day=data.day, name=data.name)
    db.add(holiday)
    db.commit()
    db.refresh(holiday)
    return {"id": holiday.id, "day": holiday.day.isoformat(), "name": holiday.name}


@router.delete("/holidays/{holiday_id}")
def delete_holiday(
    holiday_id: int, db: Session = Depends(get_db), _: User = Depends(require_role("admin"))
):
    holiday = db.get(BusinessHoliday, holiday_id)
    if holiday is None:
        raise HTTPException(status_code=404, detail="Holiday not found")
    db.delete(holiday)
    db.commit()
    return {"status": "deleted"}
