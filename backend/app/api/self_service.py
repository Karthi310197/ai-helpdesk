import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.models import ArticleFeedback, KnowledgeArticle, User
from app.schemas.help import ArticleHit, FeedbackIn, HelpAnswerOut, HelpQuestion
from app.services.embedding_service import EmbeddingUnavailable
from app.services.kb_service import generate_answer, search_articles
from app.models import ArticleFeedback, HelpEvent, KnowledgeArticle, User
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/help", tags=["help"])
RELATIVE_MARGIN = 0.08  # keep only articles close to the best match

# Simple per-user limit (in memory; fine for one server). Each question can cost a model call.
_recent_requests: dict[int, list[float]] = {}


def _check_rate_limit(user_id: int) -> None:
    now = time.monotonic()
    window = [t for t in _recent_requests.get(user_id, []) if now - t < 60]
    if len(window) >= settings.help_rate_limit_per_minute:
        _recent_requests[user_id] = window
        raise HTTPException(status_code=429, detail="Too many questions. Please wait a minute.")
    window.append(now)
    _recent_requests[user_id] = window


@router.post("/ask", response_model=HelpAnswerOut)
def ask(
    data: HelpQuestion,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _check_rate_limit(user.id)
    try:
        found = search_articles(db, data.message)
    except EmbeddingUnavailable as exc:
        logger.warning("Search unavailable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="Search is unavailable right now. You can create a ticket instead.",
        )

    hits = [(a, s) for a, s in found if s >= settings.kb_min_similarity]
    if hits:
        best = hits[0][1]
        hits = [(a, s) for a, s in hits if s >= best - RELATIVE_MARGIN]
    db.add(
        HelpEvent(
            user_id=user.id,
            matched=bool(hits),
            top_article_id=found[0][0].id if found else None,
            top_similarity=round(found[0][1], 4) if found else None,
        )
    )
    db.commit()   
        
    if not hits:
        return HelpAnswerOut(
            matched=False,
            message="I couldn't find a guide for that. You can create a ticket and a support agent will help.",
        )
        

    answer = generate_answer(data.message, hits)
    return HelpAnswerOut(
        matched=True,
        answer=answer,
        articles=[
            ArticleHit(
                id=a.id,
                title=a.title,
                category=a.category,
                steps=a.steps,
                similarity=round(s, 3),
            )
            for a, s in hits
        ],
    )


@router.post("/feedback", status_code=201)
def feedback(
    data: FeedbackIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if db.get(KnowledgeArticle, data.article_id) is None:
        raise HTTPException(status_code=404, detail="Article not found")
    db.add(ArticleFeedback(article_id=data.article_id, helped=data.helped))
    db.commit()
    return {"status": "recorded"}