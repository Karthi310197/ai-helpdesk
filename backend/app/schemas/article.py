from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ArticleIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=5, max_length=200)
    category: str = Field(min_length=1, max_length=50)
    symptoms: str = Field(min_length=10, max_length=3000)
    steps: str = Field(min_length=10, max_length=10000)
    tags: list[str] = Field(default_factory=list, max_length=15)

    @field_validator("tags")
    @classmethod
    def _tidy_tags(cls, value: list[str]) -> list[str]:
        tags = [t.strip().lower() for t in value if t.strip()]
        if any(len(t) > 40 for t in tags):
            raise ValueError("A tag can be at most 40 characters")
        return list(dict.fromkeys(tags))


class ArticleCreate(ArticleIn):
    source_ticket_id: int | None = None


class ArticleSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    category: str
    tags: list[str]
    published: bool
    created_at: datetime


class ArticleOut(ArticleSummary):
    symptoms: str
    steps: str
    source_ticket_id: int | None
