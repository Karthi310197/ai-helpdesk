from pydantic import BaseModel, Field


class HelpQuestion(BaseModel):
    message: str = Field(min_length=3, max_length=1000)


class ArticleHit(BaseModel):
    id: int
    title: str
    category: str
    steps: str
    similarity: float


class HelpAnswerOut(BaseModel):
    matched: bool
    answer: str | None = None
    message: str | None = None
    articles: list[ArticleHit] = []


class FeedbackIn(BaseModel):
    article_id: int
    helped: bool
