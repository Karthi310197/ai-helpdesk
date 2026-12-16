import json
from pathlib import Path

import pytest

from app.models import Ticket
from app.services.outbox_service import ticket_payload

SCHEMA = Path(__file__).resolve().parents[2] / "docs" / "power-automate" / "payload-schema.json"


def test_documented_schema_matches_real_payloads(db, make_user):
    if not SCHEMA.exists():
        pytest.skip("docs folder is not available here")
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    user = make_user("docs@example.com")
    ticket = Ticket(title="t", description="d", requester_id=user.id)
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    payload = ticket_payload(ticket, "ticket.created")
    assert set(payload) == set(schema["properties"])
    assert set(payload["ticket"]) == set(schema["properties"]["ticket"]["properties"])
    assert set(schema["required"]) <= set(payload)
