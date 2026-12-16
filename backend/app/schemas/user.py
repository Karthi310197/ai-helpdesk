from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

PHONE_PATTERN = r"^[0-9 +()\-]{7,20}$"


def blank_to_none(value):
    """An empty or whitespace-only string means 'not provided'."""
    if isinstance(value, str) and not value.strip():
        return None
    return value


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError(
                "Password must be at most 72 bytes (accented letters and emoji count extra)"
            )
        return value


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    role: str


class ProfileOut(UserOut):
    phone: str | None
    contact_hours: str | None
    department_id: int | None


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, pattern=PHONE_PATTERN)
    contact_hours: str | None = Field(default=None, max_length=100)
    department_id: int | None = None

    @field_validator("name", "phone", "contact_hours", mode="before")
    @classmethod
    def _blank(cls, value):
        return blank_to_none(value)
