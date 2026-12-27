import statistics
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ArticleFeedback, Change, HelpEvent, KnowledgeArticle, Problem, Ticket
from app.services.embedding_service import embed_texts
from app.services.sla_service import load_calendar, sla_state, target_days

MAX_TICKET_ROWS = 20000  # safety cap; fine for a portfolio-sized dataset
OPEN_STATUSES = ("new", "open", "pending")
STATUS_ORDER = ("new", "open", "pending", "resolved", "closed")
PRIORITY_ORDER = ("low", "medium", "high", "urgent")


def records_summary(db: Session) -> dict:
    def count(model, *conditions) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0

    return {
        "open_problems": count(Problem, Problem.status.not_in(("resolved", "closed"))),
        "known_errors": count(Problem, Problem.status == "known_error"),
        "awaiting_approval": count(Change, Change.status == "submitted"),
        "upcoming_changes": count(Change, Change.status.in_(("approved", "scheduled"))),
        "open_emergencies": count(
            Change,
            Change.change_type == "emergency",
            Change.status.not_in(("closed", "cancelled", "rejected")),
        ),
    }


def _utc(now: datetime | None) -> datetime:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc)


def period_start(days: int, now: datetime | None = None) -> datetime:
    """Midnight UTC at the start of a window of `days` calendar days that ends today."""
    today = _utc(now).date()
    first = today - timedelta(days=days - 1)
    return datetime.combine(first, datetime.min.time(), tzinfo=timezone.utc)


def _day(value: datetime) -> date:
    return value.astimezone(timezone.utc).date()


def _rate(part: int, whole: int) -> float | None:
    """A share between 0 and 1, or None when there is nothing to divide by.
    Capped at 1 because feedback buttons can be clicked more than once."""
    return round(min(part / whole, 1.0), 3) if whole else None


def sla_summary(db: Session, start: datetime, now: datetime, scope: tuple = ()) -> dict:
    calendar = load_calendar(db)
    open_tickets = db.scalars(
        select(Ticket)
        .where(Ticket.status.not_in(("resolved", "closed")), Ticket.sla_due_at.is_not(None), *scope)
        .limit(MAX_TICKET_ROWS)
    ).all()
    counts = Counter(sla_state(t, calendar, now) for t in open_tickets)
    finished = db.execute(
        select(Ticket.resolved_at, Ticket.sla_due_at)
        .where(Ticket.resolved_at >= start, Ticket.sla_due_at.is_not(None), *scope)
        .limit(MAX_TICKET_ROWS)
    ).all()
    met = sum(1 for row in finished if row.resolved_at <= row.sla_due_at)
    return {
        "target_business_days": settings.sla_business_days,
        "targets": target_days(),
        "timezone": calendar.timezone_name,
        "open": {
            "on_track": counts.get("on_track", 0),
            "at_risk": counts.get("at_risk", 0),
            "breached": counts.get("breached", 0),
            "paused": counts.get("paused", 0),
        },
        "finished": {
            "met": met,
            "missed": len(finished) - met,
            "met_rate": _rate(met, len(finished)),
        },
    }


def build_summary(
    db: Session, days: int, now: datetime | None = None, assignee_id: int | None = None
) -> dict:
    """With an assignee_id, only that person's tickets are counted and the
    company-wide sections (self-service, guides, problems and changes) are left out."""
    now = _utc(now)
    start = period_start(days, now)
    scope = () if assignee_id is None else (Ticket.assignee_id == assignee_id,)

    created = db.execute(
        select(Ticket.priority, Ticket.category, Ticket.created_at, Ticket.ai_summary)
        .where(Ticket.created_at >= start, *scope)
        .limit(MAX_TICKET_ROWS)
    ).all()
    resolved = db.execute(
        select(Ticket.created_at, Ticket.resolved_at)
        .where(Ticket.resolved_at >= start, *scope)
        .limit(MAX_TICKET_ROWS)
    ).all()
    status_now = {
        status: count
        for status, count in db.execute(
            select(Ticket.status, func.count()).where(*scope).group_by(Ticket.status)
        )
    }

    created_by_day = Counter(_day(row.created_at) for row in created)
    resolved_by_day = Counter(_day(row.resolved_at) for row in resolved)
    first_day = start.date()
    daily = []
    for offset in range(days):
        day = first_day + timedelta(days=offset)
        daily.append(
            {
                "date": day.isoformat(),
                "created": created_by_day.get(day, 0),
                "resolved": resolved_by_day.get(day, 0),
            }
        )

    hours = [(row.resolved_at - row.created_at).total_seconds() / 3600 for row in resolved]
    hours = [h for h in hours if h >= 0]
    resolution = {
        "resolved_count": len(hours),
        "avg_hours": round(statistics.fmean(hours), 1) if hours else None,
        "median_hours": round(statistics.median(hours), 1) if hours else None,
    }

    by_priority = Counter(row.priority for row in created)
    by_category = Counter(row.category or "uncategorized" for row in created)

    asked, answered = db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(case((HelpEvent.matched.is_(True), 1), else_=0)), 0),
        ).where(HelpEvent.created_at >= start)
    ).one()
    yes, no = db.execute(
        select(
            func.coalesce(func.sum(case((ArticleFeedback.helped.is_(True), 1), else_=0)), 0),
            func.coalesce(func.sum(case((ArticleFeedback.helped.is_(False), 1), else_=0)), 0),
        ).where(ArticleFeedback.created_at >= start)
    ).one()
    asked, answered, yes, no = int(asked), int(answered), int(yes), int(no)

    article_rows = db.execute(
        select(
            KnowledgeArticle.id,
            KnowledgeArticle.title,
            KnowledgeArticle.category,
            func.coalesce(func.sum(case((ArticleFeedback.helped.is_(True), 1), else_=0)), 0).label(
                "yes"
            ),
            func.coalesce(func.sum(case((ArticleFeedback.helped.is_(False), 1), else_=0)), 0).label(
                "no"
            ),
        )
        .outerjoin(
            ArticleFeedback,
            (ArticleFeedback.article_id == KnowledgeArticle.id)
            & (ArticleFeedback.created_at >= start),
        )
        .where(KnowledgeArticle.published)
        .group_by(KnowledgeArticle.id, KnowledgeArticle.title, KnowledgeArticle.category)
    ).all()
    articles = sorted(
        (
            {
                "id": row.id,
                "title": row.title,
                "category": row.category,
                "yes": int(row.yes),
                "no": int(row.no),
                "helped_rate": _rate(int(row.yes), int(row.yes) + int(row.no)),
            }
            for row in article_rows
        ),
        key=lambda a: (-(a["yes"] + a["no"]), a["title"]),
    )[:15]

    summary = {
        "days": days,
        "scope": "all" if assignee_id is None else "mine",
        "generated_at": now.isoformat(),
        "totals": {
            "created": len(created),
            "resolved": len(resolved),
            "open_now": sum(status_now.get(s, 0) for s in OPEN_STATUSES),
            "triaged": sum(1 for row in created if row.ai_summary),
        },
        "by_status_now": {s: status_now.get(s, 0) for s in STATUS_ORDER},
        "by_priority": {p: by_priority.get(p, 0) for p in PRIORITY_ORDER},
        "by_category": dict(by_category.most_common()),
        "daily": daily,
        "resolution": resolution,
        "self_service": {
            "asked": asked,
            "answered": answered,
            "no_match": asked - answered,
            "feedback_yes": yes,
            "feedback_no": no,
            "answer_rate": _rate(answered, asked),
            "feedback_rate": _rate(yes + no, answered),
            "solved_rate_of_responses": _rate(yes, yes + no),
            "deflection_rate": _rate(yes, asked),
        },
        "articles": articles,
        "sla": sla_summary(db, start, now, scope),
        "records": records_summary(db),
    }
    if assignee_id is not None:
        summary.update(self_service=None, articles=[], records=None)
    return summary


def find_knowledge_gaps(
    db: Session, days: int, now: datetime | None = None, limit: int = 100
) -> dict:
    """Recent tickets whose best guide is below the similarity threshold, grouped by category."""
    start = period_start(days, _utc(now))
    tickets = db.execute(
        select(Ticket.title, Ticket.description, Ticket.category)
        .where(Ticket.created_at >= start)
        .order_by(Ticket.id.desc())
        .limit(limit)
    ).all()
    threshold = settings.kb_min_similarity
    result: dict = {
        "days": days,
        "checked": len(tickets),
        "uncovered": 0,
        "coverage_rate": None,
        "threshold": threshold,
        "groups": [],
    }
    if not tickets:
        return result

    vectors = embed_texts([f"{t.title}. {t.description}"[:1000] for t in tickets], kind="query")
    uncovered: list[tuple[str, str, float]] = []
    for ticket, vector in zip(tickets, vectors):
        best = 0.0
        if any(vector):
            distance = KnowledgeArticle.embedding.cosine_distance(vector)
            nearest = db.scalar(
                select(distance)
                .where(KnowledgeArticle.published, KnowledgeArticle.embedding.is_not(None))
                .order_by(distance)
                .limit(1)
            )
            if nearest is not None and nearest == nearest:  # skip NULL and NaN
                best = 1.0 - float(nearest)
        if best < threshold:
            uncovered.append((ticket.category or "uncategorized", ticket.title, best))

    groups: dict[str, dict] = {}
    for category, title, best in uncovered:
        group = groups.setdefault(
            category, {"category": category, "count": 0, "similarity_total": 0.0, "examples": []}
        )
        group["count"] += 1
        group["similarity_total"] += best
        if len(group["examples"]) < 3:
            group["examples"].append(title[:80])

    result["uncovered"] = len(uncovered)
    result["coverage_rate"] = round(1 - len(uncovered) / len(tickets), 3)
    result["groups"] = sorted(
        (
            {
                "category": g["category"],
                "count": g["count"],
                "share": round(g["count"] / len(tickets), 3),
                "avg_similarity": round(g["similarity_total"] / g["count"], 3),
                "examples": g["examples"],
            }
            for g in groups.values()
        ),
        key=lambda g: (-g["count"], g["category"]),
    )[:10]
    return result
