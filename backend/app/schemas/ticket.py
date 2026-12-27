from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.catalog import DepartmentOut
from app.schemas.group import GroupRef
from app.schemas.user import PHONE_PATTERN, UserOut, blank_to_none

TicketStatus = Literal["new", "open", "pending", "resolved", "closed"]
TicketPriority = Literal["low", "medium", "high", "urgent"]
TicketType = Literal["incident", "request"]  # problem and change records come later
ResolutionCode = Literal["resolved_by_user", "solved_by_on_call", "solution_provided"]


class TicketCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=1, max_length=10000)
    ticket_type: TicketType = "incident"
    category: str | None = Field(default=None, max_length=50)
    subcategory: str | None = Field(default=None, max_length=50)
    department_id: int | None = None
    # Anything left blank is taken from the user's profile
    contact_name: str | None = Field(default=None, max_length=100)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    contact_hours: str | None = Field(default=None, max_length=100)
    save_to_profile: bool = False

    @field_validator(
        "category",
        "subcategory",
        "contact_name",
        "contact_email",
        "contact_phone",
        "contact_hours",
        mode="before",
    )
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class TicketUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    category: str | None = Field(default=None, max_length=50)
    subcategory: str | None = Field(default=None, max_length=50)
    assignee_id: int | None = None
    department_id: int | None = None
    group_id: int | None = None
    resolution_code: ResolutionCode | None = None
    resolution_note: str | None = Field(default=None, max_length=2000)

    @field_validator("category", "subcategory", "resolution_note", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class SelfResolveIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class EscalateIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=5, max_length=1000)


class CommentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    body: str = Field(min_length=1, max_length=5000)
    internal: bool = False  # staff only: hidden from the requester, no email


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    author: UserOut
    body: str
    is_ai_draft: bool
    is_internal: bool
    created_at: datetime


class StatusChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    changed_by_id: int | None
    created_at: datetime


class SlaInfo(BaseModel):
    state: Literal["none", "on_track", "at_risk", "breached", "paused", "met", "missed"]
    due_at: datetime | None
    target_minutes: int | None
    remaining_minutes: int | None
    business_timezone: str


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    ticket_type: str
    title: str
    description: str
    status: str
    priority: str
    category: str | None
    subcategory: str | None
    department: DepartmentOut | None
    group: GroupRef | None = None
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    contact_hours: str | None
    resolution_code: str | None
    resolution_note: str | None
    escalation_level: int
    escalated_at: datetime | None
    ai_summary: str | None
    ai_confidence: float | None
    requester: UserOut
    assignee: UserOut | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    sla: SlaInfo | None = None


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    content_type: str
    size_bytes: int
    width: int
    height: int
    created_at: datetime
    uploader: UserOut


class TicketDetail(TicketOut):
    comments: list[CommentOut] = []
    status_history: list[StatusChangeOut] = []
    attachments: list[AttachmentOut] = []


class TicketPage(BaseModel):
    items: list[TicketOut]
    total: int
    page: int
    page_size: int


class SimilarTicket(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str
    resolution_code: str | None
    resolution_note: str | None
    resolved_at: datetime | None
