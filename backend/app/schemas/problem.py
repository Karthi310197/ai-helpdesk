from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.ticket import TicketPriority
from app.schemas.user import UserOut, blank_to_none

ProblemStatus = Literal["new", "investigating", "known_error", "resolved", "closed"]


class ProblemCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=1, max_length=10000)
    priority: TicketPriority = "medium"
    category: str | None = Field(default=None, max_length=50)
    incident_number: str | None = Field(default=None, max_length=20)

    @field_validator("category", "incident_number", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class ProblemUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=10000)
    status: ProblemStatus | None = None
    priority: TicketPriority | None = None
    category: str | None = Field(default=None, max_length=50)
    root_cause: str | None = Field(default=None, max_length=5000)
    workaround: str | None = Field(default=None, max_length=5000)
    assignee_id: int | None = None

    @field_validator("category", "root_cause", "workaround", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class IncidentLinkIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    number: str = Field(min_length=1, max_length=20)


class IncidentRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str
    status: str
    priority: str
    created_at: datetime


class ProblemRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str
    status: str
    workaround: str | None


class ProblemHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    changed_by_id: int
    created_at: datetime


class ProblemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str
    description: str
    status: str
    priority: str
    category: str | None
    root_cause: str | None
    workaround: str | None
    created_by: UserOut
    assignee: UserOut | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    incident_count: int = 0


class ProblemDetail(ProblemOut):
    incidents: list[IncidentRef] = []
    history: list[ProblemHistoryOut] = []
    allowed_transitions: list[str] = []


class ProblemPage(BaseModel):
    items: list[ProblemOut]
    total: int
    page: int
    page_size: int
