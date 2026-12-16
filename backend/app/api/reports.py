from collections import Counter
from datetime import datetime, timezone
from io import BytesIO

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_role
from app.core.db import get_db
from app.models import Ticket, User

router = APIRouter(prefix="/reports", tags=["reports"])

MAX_ROWS = 5000
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADERS = [
    "Ticket ID",
    "Title",
    "Status",
    "Priority",
    "Category",
    "Requester",
    "Assignee",
    "Created (UTC)",
    "Resolved (UTC)",
]
WIDTHS = [10, 48, 12, 10, 12, 22, 22, 18, 18]


def _set_text(ws, row: int, col: int, value):
    """Ticket text must never turn into an Excel formula, so force the cell type to string."""
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str):
        cell.data_type = "s"
    return cell


def _naive_utc(value: datetime | None) -> datetime | None:
    """Excel has no time zones, so store UTC and label the column."""
    return value.astimezone(timezone.utc).replace(tzinfo=None) if value else None


def build_workbook(tickets: list[Ticket]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Tickets"

    for col, name in enumerate(HEADERS, start=1):
        ws.cell(row=1, column=col, value=name).font = Font(bold=True)
        ws.column_dimensions[get_column_letter(col)].width = WIDTHS[col - 1]

    for row, t in enumerate(tickets, start=2):
        ws.cell(row=row, column=1, value=t.id)
        _set_text(ws, row, 2, t.title)
        _set_text(ws, row, 3, t.status)
        _set_text(ws, row, 4, t.priority)
        _set_text(ws, row, 5, t.category)
        _set_text(ws, row, 6, t.requester.name)
        _set_text(ws, row, 7, t.assignee.name if t.assignee else None)
        for col, value in ((8, t.created_at), (9, t.resolved_at)):
            ws.cell(row=row, column=col, value=_naive_utc(value)).number_format = "yyyy-mm-dd hh:mm"

    # Excel wants a table to have at least one data row, so an empty report keeps one blank row
    last_row = max(len(tickets) + 1, 2)
    table = Table(displayName="TicketTable", ref=f"A1:{get_column_letter(len(HEADERS))}{last_row}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)
    ws.freeze_panes = "A2"

    summary = wb.create_sheet("Summary")
    status_counts = Counter(t.status for t in tickets)
    priority_counts = Counter(t.priority for t in tickets)
    hours = [
        (t.resolved_at - t.created_at).total_seconds() / 3600
        for t in tickets
        if t.resolved_at and t.created_at
    ]
    rows: list[tuple[str, object]] = [
        ("Generated (UTC)", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")),
        ("Total tickets", len(tickets)),
    ]
    rows += [
        (f"Status: {s}", status_counts.get(s, 0))
        for s in ("new", "open", "pending", "resolved", "closed")
    ]
    rows += [
        (f"Priority: {p}", priority_counts.get(p, 0)) for p in ("low", "medium", "high", "urgent")
    ]
    rows.append(("Average hours to resolve", round(sum(hours) / len(hours), 1) if hours else "n/a"))
    summary.column_dimensions["A"].width = 28
    summary.column_dimensions["B"].width = 20
    for row, (label, value) in enumerate(rows, start=1):
        _set_text(summary, row, 1, label).font = Font(bold=True)
        _set_text(summary, row, 2, value)

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@router.get("/tickets.xlsx")
def tickets_report(
    db: Session = Depends(get_db), _: User = Depends(require_role("agent", "admin"))
):
    tickets = db.scalars(
        select(Ticket)
        .options(joinedload(Ticket.requester), joinedload(Ticket.assignee))
        .order_by(Ticket.id)
        .limit(MAX_ROWS)
    ).all()
    return Response(
        content=build_workbook(list(tickets)),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="tickets-report.xlsx"'},
    )
