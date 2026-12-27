import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.db import get_db
from app.models import KnowledgeArticle, Ticket, User
from app.schemas.article import ArticleCreate, ArticleIn, ArticleOut, ArticleSummary
from app.services.embedding_service import EmbeddingUnavailable, embed_texts
from app.services.kb_service import article_text
from app.services.taxonomy_service import validate_classification

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/articles", tags=["knowledge base"])

# Agents write drafts. An admin decides what users get to see
staff = require_role("agent", "admin")
admin_only = require_role("admin")


def get_article(db: Session, article_id: int) -> KnowledgeArticle:
    article = db.get(KnowledgeArticle, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


def check(db: Session, data: ArticleIn, article: KnowledgeArticle | None = None) -> None:
    same_title = select(KnowledgeArticle.id).where(
        func.lower(KnowledgeArticle.title) == data.title.lower()
    )
    if article is not None:
        same_title = same_title.where(KnowledgeArticle.id != article.id)
    if db.scalar(same_title) is not None:
        raise HTTPException(status_code=409, detail="There is already an article with that title")
    if article is None or data.category != article.category:
        problem = validate_classification(db, data.category, None)
        if problem:
            raise HTTPException(status_code=422, detail=problem)


def embed(article: KnowledgeArticle) -> None:
    """Without an embedding the article cannot be found, so publishing needs one."""
    text = article_text(article.title, article.symptoms, article.tags)
    try:
        [article.embedding] = embed_texts([text], kind="document")
    except EmbeddingUnavailable as exc:
        logger.warning("Article %s has no embedding yet: %s", article.id, exc)
        article.embedding = None


def require_searchable(article: KnowledgeArticle) -> None:
    if article.embedding is None:
        raise HTTPException(
            status_code=503, detail="Search is unavailable right now, so it cannot be published"
        )


@router.get("", response_model=list[ArticleSummary])
def list_articles(
    q: str | None = Query(None, max_length=100),
    published: bool | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(staff),
):
    query = select(KnowledgeArticle).order_by(func.lower(KnowledgeArticle.title)).limit(500)
    if published is not None:
        query = query.where(KnowledgeArticle.published.is_(published))
    if q and q.strip():
        needle = q.strip()
        query = query.where(
            or_(
                *(
                    column.icontains(needle, autoescape=True)
                    for column in (
                        KnowledgeArticle.title,
                        KnowledgeArticle.symptoms,
                        KnowledgeArticle.steps,
                        func.array_to_string(KnowledgeArticle.tags, " "),
                    )
                )
            )
        )
    return list(db.scalars(query))


@router.get("/{article_id}", response_model=ArticleOut)
def read_article(article_id: int, db: Session = Depends(get_db), _: User = Depends(staff)):
    return get_article(db, article_id)


@router.post("", response_model=ArticleOut, status_code=201)
def create_article(data: ArticleCreate, db: Session = Depends(get_db), _: User = Depends(staff)):
    check(db, data)
    if data.source_ticket_id is not None and db.get(Ticket, data.source_ticket_id) is None:
        raise HTTPException(status_code=422, detail="That ticket does not exist")
    article = KnowledgeArticle(**data.model_dump(), published=False)
    embed(article)
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


@router.put("/{article_id}", response_model=ArticleOut)
def update_article(
    article_id: int, data: ArticleIn, db: Session = Depends(get_db), user: User = Depends(staff)
):
    article = get_article(db, article_id)
    if article.published and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only an admin can change a published article")
    check(db, data, article)
    for field, value in data.model_dump().items():
        setattr(article, field, value)
    embed(article)
    if article.published:
        require_searchable(article)
    db.commit()
    db.refresh(article)
    return article


@router.post("/{article_id}/publish", response_model=ArticleOut)
def publish(article_id: int, db: Session = Depends(get_db), _: User = Depends(admin_only)):
    article = get_article(db, article_id)
    if article.embedding is None:
        embed(article)
        require_searchable(article)
    article.published = True
    db.commit()
    db.refresh(article)
    return article


@router.post("/{article_id}/unpublish", response_model=ArticleOut)
def unpublish(article_id: int, db: Session = Depends(get_db), _: User = Depends(admin_only)):
    article = get_article(db, article_id)
    article.published = False
    db.commit()
    db.refresh(article)
    return article


@router.delete("/{article_id}")
def delete_article(article_id: int, db: Session = Depends(get_db), _: User = Depends(admin_only)):
    db.delete(get_article(db, article_id))
    db.commit()
    return {"status": "deleted"}
