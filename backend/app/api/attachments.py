import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.rate_limit import check_rate_limit
from app.models import Attachment, Ticket, User
from app.schemas.ticket import AttachmentOut
from app.services import attachment_service as files

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tickets", tags=["attachments"])

STAFF_ROLES = ("agent", "admin")


def _ticket_for_user(db: Session, ticket_id: int, user: User) -> Ticket:
    """Requesters only 'see' their own tickets; anyone else gets a 404."""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or (user.role not in STAFF_ROLES and ticket.requester_id != user.id):
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


def _attachment_for(db: Session, ticket: Ticket, attachment_id: int) -> Attachment:
    attachment = db.get(Attachment, attachment_id)
    if attachment is None or attachment.ticket_id != ticket.id:
        raise HTTPException(status_code=404, detail="Image not found")
    return attachment


@router.post("/{ticket_id}/attachments", response_model=AttachmentOut, status_code=201)
def upload_attachment(
    ticket_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_rate_limit(
        "uploads",
        user.id,
        settings.upload_rate_limit_per_minute,
        "Too many uploads. Please wait a minute.",
    )
    ticket = _ticket_for_user(db, ticket_id, user)
    if ticket.status == "closed" and user.role not in STAFF_ROLES:
        raise HTTPException(status_code=409, detail="This ticket is closed")

    # Read at most one byte more than the limit, so a huge upload never sits in memory
    raw = file.file.read(settings.upload_max_bytes + 1)
    if len(raw) > settings.upload_max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"The image is larger than {settings.upload_max_bytes // 1_000_000} MB",
        )
    try:
        image = files.clean_image(raw)
    except files.UploadRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # Lock the ticket row, so two uploads at once cannot both pass the per-ticket limit
    db.execute(select(Ticket.id).where(Ticket.id == ticket.id).with_for_update())
    count = db.scalar(
        select(func.count()).select_from(Attachment).where(Attachment.ticket_id == ticket.id)
    )
    if (count or 0) >= settings.upload_max_per_ticket:
        raise HTTPException(
            status_code=409,
            detail=f"A ticket can have at most {settings.upload_max_per_ticket} images",
        )
    used = db.scalar(select(func.coalesce(func.sum(Attachment.size_bytes), 0)))
    if (used or 0) + len(image.data) > settings.upload_max_total_bytes:
        raise HTTPException(status_code=507, detail="Image storage is full on this demo")

    stored_name = files.new_stored_name(image.extension)
    files.write_file(stored_name, image.data)
    attachment = Attachment(
        ticket_id=ticket.id,
        uploader_id=user.id,
        filename=files.safe_display_name(file.filename, image.extension),
        stored_name=stored_name,
        content_type=image.content_type,
        size_bytes=len(image.data),
        width=image.width,
        height=image.height,
    )
    db.add(attachment)
    try:
        db.commit()
    except Exception:
        db.rollback()
        files.remove_file(stored_name)  # no database row means no file either
        raise
    db.refresh(attachment)
    return attachment


@router.get("/{ticket_id}/attachments/{attachment_id}")
def download_attachment(
    ticket_id: int,
    attachment_id: int,
    download: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = _ticket_for_user(db, ticket_id, user)
    attachment = _attachment_for(db, ticket, attachment_id)
    path = files.file_path(attachment.stored_name)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The image file is missing")
    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.filename,
        content_disposition_type="attachment" if download else "inline",
        headers={
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{ticket_id}/attachments/{attachment_id}")
def delete_attachment(
    ticket_id: int,
    attachment_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    ticket = _ticket_for_user(db, ticket_id, user)
    attachment = _attachment_for(db, ticket, attachment_id)
    if user.role not in STAFF_ROLES:
        if attachment.uploader_id != user.id:
            raise HTTPException(status_code=403, detail="You can only remove your own images")
        if ticket.status == "closed":
            raise HTTPException(status_code=409, detail="This ticket is closed")
    stored_name = attachment.stored_name
    db.delete(attachment)
    db.commit()
    try:
        files.remove_file(stored_name)
    except OSError:
        logger.warning("Could not delete image file %s", stored_name)  # harmless leftover
    return {"status": "deleted"}
