"""Sends queued outbox events. Run it as its own process:
python -m app.workers.outbox_worker
"""

import json
import logging
import signal
import smtplib
import time
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import OutboxEvent
from app.services.email_service import send_email
from app.services.sla_service import run_sla_check
from app.services.webhook_signing import sign

logger = logging.getLogger("outbox")
MAX_BACKOFF_SECONDS = 1800


class DeliveryError(Exception):
    """An event could not be delivered. The message is short and safe to store."""


def deliver_webhook(event: OutboxEvent) -> None:
    if not settings.webhook_url:
        raise DeliveryError("WEBHOOK_URL is not set")
    body = json.dumps(event.payload, sort_keys=True, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    headers = {
        "Content-Type": "application/json",
        "X-Event-Id": str(event.payload.get("event_id", "")),
        "X-Event-Type": event.event_type,
        "X-Timestamp": timestamp,
    }
    if settings.webhook_secret:
        headers["X-Signature"] = sign(timestamp, body, settings.webhook_secret)
    if settings.webhook_token:
        headers["X-Webhook-Token"] = settings.webhook_token
    try:
        response = httpx.post(settings.webhook_url, content=body, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        raise DeliveryError(exc.__class__.__name__) from exc
    if not 200 <= response.status_code < 300:
        raise DeliveryError(f"HTTP {response.status_code}")


def deliver_email(event: OutboxEvent) -> None:
    if not settings.smtp_host:
        raise DeliveryError("SMTP_HOST is not set")
    try:
        send_email(event.payload)
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError(exc.__class__.__name__) from exc
    except (KeyError, ValueError) as exc:  # a malformed event will never succeed
        raise DeliveryError("InvalidMessage") from exc


def deliver(event: OutboxEvent) -> None:
    if event.channel == "webhook":
        deliver_webhook(event)
    elif event.channel == "email":
        deliver_email(event)
    else:
        raise DeliveryError(f"Unknown channel '{event.channel}'")


def process_one(session_factory: sessionmaker = SessionLocal) -> bool:
    """Deliver one due event. Returns False when nothing is due.
    FOR UPDATE SKIP LOCKED lets several workers run without sending the same event twice."""
    with session_factory() as db:
        event = db.scalar(
            select(OutboxEvent)
            .where(
                OutboxEvent.status == "pending",
                OutboxEvent.next_attempt_at <= datetime.now(timezone.utc),
            )
            .order_by(OutboxEvent.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            return False
        try:
            deliver(event)
        except Exception as exc:  # any failure becomes a retry, never a crash loop
            reason = str(exc) if isinstance(exc, DeliveryError) else exc.__class__.__name__
            event.retry_count += 1
            event.last_error = reason[:200]
            if event.retry_count >= settings.outbox_max_attempts:
                event.status = "failed"
            else:
                delay = min(30 * 2 ** (event.retry_count - 1), MAX_BACKOFF_SECONDS)
                event.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
            logger.warning(
                "Event %s (%s) failed: %s [attempt %s]",
                event.id,
                event.event_type,
                reason,
                event.retry_count,
            )
        else:
            event.status = "sent"
            event.sent_at = datetime.now(timezone.utc)
            event.last_error = None
            logger.info("Event %s (%s) delivered", event.id, event.event_type)
        db.commit()
        return True


def run_forever() -> None:
    stop = False

    def _stop(*_args) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logger.info("Outbox worker started")
    next_sla_check = 0.0
    while not stop:
        try:
            worked = process_one()
        except Exception:
            logger.exception("Outbox worker error")
            worked = False
        if time.monotonic() >= next_sla_check:
            next_sla_check = time.monotonic() + settings.sla_check_seconds
            try:
                result = run_sla_check()
                if any(result.values()):
                    logger.info("SLA check: %s", result)
            except Exception:
                logger.exception("SLA check error")
        if not worked:
            time.sleep(settings.outbox_poll_seconds)
    logger.info("Outbox worker stopped")


if __name__ == "__main__":
    run_forever()
