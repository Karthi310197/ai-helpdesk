from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserOut, blank_to_none

Channel = Literal["phone", "email", "walk_in", "chat"]
InteractionStatus = Literal["open", "resolved", "linked"]


class InteractionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    channel: Channel
    caller_id: int
    subject: str = Field(min_length=3, max_length=200)
    details: str = Field(min_length=1, max_length=10000)


class LinkIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    ticket_number: str = Field(min_length=1, max_length=20)


class ResolveIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)


class TicketRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    title: str


class InteractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    channel: str
    status: str
    subject: str
    details: str
    resolution_note: str | None
    caller: UserOut
    logged_by: UserOut
    ticket: TicketRef | None
    created_at: datetime


class InteractionPage(BaseModel):
    items: list[InteractionOut]
    total: int
