from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.user import UserOut, blank_to_none


class GroupRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class GroupOut(GroupRef):
    description: str | None
    members: list[UserOut]


class GroupIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=200)
    member_ids: list[int] = Field(default_factory=list, max_length=200)

    @field_validator("description", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)
