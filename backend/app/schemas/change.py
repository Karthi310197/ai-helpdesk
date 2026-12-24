from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserOut, blank_to_none

ChangeType = Literal["standard", "normal", "emergency"]
Risk = Literal["low", "medium", "high"]
ChangeStatus = Literal[
    "draft",
    "submitted",
    "approved",
    "scheduled",
    "implementing",
    "implemented",
    "closed",
    "rejected",
    "cancelled",
]


class ChangeFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str | None = Field(default=None, max_length=5000)
    implementation_plan: str | None = Field(default=None, max_length=5000)
    test_plan: str | None = Field(default=None, max_length=5000)
    rollback_plan: str | None = Field(default=None, max_length=5000)
    planned_start: AwareDatetime | None = None
    planned_end: AwareDatetime | None = None
    problem_number: str | None = Field(default=None, max_length=20)

    @field_validator(
        "reason",
        "implementation_plan",
        "test_plan",
        "rollback_plan",
        "problem_number",
        mode="before",
    )
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class ChangeCreate(ChangeFields):
    title: str = Field(min_length=3, max_length=200)
    change_type: ChangeType = "normal"
    risk: Risk = "medium"


class ChangeUpdate(ChangeFields):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    change_type: ChangeType | None = None
    risk: Risk | None = None
    assignee_id: int | None = None


class TransitionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    to: ChangeStatus
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class ProblemLink(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str


class ChangeHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    note: str | None
    changed_by: UserOut
    created_at: datetime


class ChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str
    change_type: str
    risk: str
    status: str
    reason: str | None
    implementation_plan: str | None
    test_plan: str | None
    rollback_plan: str | None
    planned_start: datetime | None
    planned_end: datetime | None
    problem: ProblemLink | None
    created_by: UserOut
    assignee: UserOut | None
    approved_by: UserOut | None
    approved_at: datetime | None
    updated_at: datetime


class ChangeDetail(ChangeOut):
    history: list[ChangeHistoryOut] = []
    allowed_transitions: list[str] = []
    overlaps: list[str] = []


class ChangePage(BaseModel):
    items: list[ChangeOut]
    total: int
