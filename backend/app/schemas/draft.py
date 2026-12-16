from typing import Literal

from pydantic import BaseModel


class DraftArticle(BaseModel):
    id: int
    title: str


class DraftOut(BaseModel):
    reply: str
    source: Literal["ai", "template"]
    articles: list[DraftArticle] = []
    warnings: list[str] = []
