from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer


def _iso_utc(d: datetime) -> str:
    return d.isoformat() + "Z" if d.tzinfo is None else d.isoformat()


UTC = Annotated[datetime, PlainSerializer(_iso_utc, return_type=str, when_used="unless-none")]


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    name: str
    role: str
    is_active: bool
    daily_limit: int | None
    created_at: UTC
    used_24h: int | None = None


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(default="", max_length=120)
    password: str = Field(min_length=8, max_length=200)
    role: Literal["user", "admin"] = "user"
    daily_limit: int | None = Field(default=None, ge=0)


class UserUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None
    daily_limit: int | None = Field(default=None, ge=0)
    password: str | None = Field(default=None, min_length=8, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    user: UserOut


class ModelOut(BaseModel):
    key: str
    label: str
    lane: str
    available: bool


class TaskCreate(BaseModel):
    title: str = Field(default="", max_length=200)
    prompt: str = Field(min_length=1, max_length=50000)
    system_prompt: str = Field(default="", max_length=20000)
    model: str = "auto"
    private: bool = False
    browser: bool = False  # drive a real browser step by step
    portal_id: str | None = None  # saved login from Portal credentials


class BulkCreate(BaseModel):
    title_prefix: str = Field(default="Task", max_length=150)
    prompts: list[str]
    system_prompt: str = Field(default="", max_length=20000)
    model: str = "auto"
    private: bool = False


class TaskRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    status: str
    model_key: str
    resolved_model: str
    private: bool
    browser: bool = False
    portal_id: str | None = None
    prompt_tokens: int
    completion_tokens: int
    created_at: UTC
    started_at: UTC | None
    finished_at: UTC | None
    user_email: str | None = None


class TaskOut(TaskRow):
    prompt: str
    system_prompt: str
    result: str | None
    error: str | None
    batch_id: str | None


class TaskPage(BaseModel):
    items: list[TaskRow]
    total: int


class BulkOut(BaseModel):
    batch_id: str
    created: int
