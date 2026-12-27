"""Load articles from data/kb/articles.md into the database, with embeddings.

Run inside the api container (it can reach Ollama). Safe to repeat: articles are matched by title,
and ones that already exist are left alone, so edits made in the app are kept.
    docker compose exec api python -m scripts.import_articles
    docker compose exec api python -m scripts.import_articles --overwrite  # take the file's text
"""

import sys
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models import KnowledgeArticle
from app.services.embedding_service import embed_texts
from app.services.kb_service import article_text, parse_articles

ARTICLES_FILE = Path(__file__).resolve().parent.parent / "data" / "kb" / "articles.md"


def main() -> None:
    articles = parse_articles(ARTICLES_FILE.read_text(encoding="utf-8"))
    vectors = embed_texts(
        [article_text(a["title"], a["symptoms"], a["tags"]) for a in articles],
        kind="document",
    )
    overwrite = "--overwrite" in sys.argv[1:]
    created = updated = skipped = 0
    with SessionLocal() as db:
        for data, vector in zip(articles, vectors):
            row = db.scalar(select(KnowledgeArticle).where(KnowledgeArticle.title == data["title"]))
            if row is None:
                db.add(KnowledgeArticle(**data, embedding=vector))
                created += 1
            elif not overwrite:
                skipped += 1
            else:
                for key, value in data.items():
                    setattr(row, key, value)
                row.embedding = vector
                updated += 1
        db.commit()
    print(
        f"Imported with '{settings.embedding_provider}' embeddings: {created} created, {updated} updated, {skipped} skipped"
    )


if __name__ == "__main__":
    main()
