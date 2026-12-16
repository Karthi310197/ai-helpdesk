from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.api.reports import HEADERS
from app.models import Ticket


@pytest.fixture()
def staff(make_user, auth_headers):
    make_user("agent@example.com", role="agent", name="Sam Agent")
    return auth_headers("agent@example.com")


def add_ticket(db, requester, **values):
    ticket = Ticket(
        title=values.pop("title", "Printer jam"),
        description="d",
        requester_id=requester.id,
        **values,
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)
    return ticket


def open_report(client, headers):
    response = client.get("/reports/tickets.xlsx", headers=headers)
    assert response.status_code == 200, response.text
    return response, load_workbook(BytesIO(response.content))


def test_requires_staff(client, make_user, auth_headers):
    make_user("user@example.com")
    assert client.get("/reports/tickets.xlsx").status_code == 401
    assert (
        client.get("/reports/tickets.xlsx", headers=auth_headers("user@example.com")).status_code
        == 403
    )


def test_report_structure(client, db, make_user, staff):
    requester = make_user("user@example.com", name="Alex Example")
    first = add_ticket(db, requester, title="First", status="open", priority="high")
    add_ticket(db, requester, title="Second")
    response, wb = open_report(client, staff)
    assert "spreadsheetml" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    assert wb.sheetnames == ["Tickets", "Summary"]
    ws = wb["Tickets"]
    assert [c.value for c in ws[1]] == HEADERS
    assert ws["A2"].value == first.id
    assert ws["B2"].value == "First"
    assert ws["F2"].value == "Alex Example"
    assert ws.tables["TicketTable"].ref == "A1:I3"


def test_empty_report_is_still_a_valid_workbook(client, staff):
    _, wb = open_report(client, staff)
    assert wb["Tickets"].tables["TicketTable"].ref == "A1:I2"


def test_ticket_text_never_becomes_a_formula(client, db, make_user, staff):
    requester = make_user("user@example.com")
    add_ticket(db, requester, title='=HYPERLINK("http://evil.example","x")')
    _, wb = open_report(client, staff)
    cell = wb["Tickets"]["B2"]
    assert cell.data_type == "s"
    assert cell.value.startswith("=")


def test_summary_counts_and_average(client, db, make_user, staff):
    requester = make_user("user@example.com")
    add_ticket(db, requester, status="open")
    add_ticket(
        db,
        requester,
        status="resolved",
        resolved_at=datetime.now(timezone.utc) + timedelta(hours=2),
    )
    _, wb = open_report(client, staff)
    summary = {row[0].value: row[1].value for row in wb["Summary"].iter_rows()}
    assert summary["Total tickets"] == 2
    assert summary["Status: open"] == 1
    assert summary["Status: resolved"] == 1
    assert isinstance(summary["Average hours to resolve"], (int, float))
