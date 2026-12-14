import uuid
from datetime import datetime, timezone

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    """Naive UTC timestamp (stored as UTC; the API adds the 'Z' when serialising)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # user | admin
    is_active: Mapped[bool] = mapped_column(default=True)
    daily_limit: Mapped[int | None] = mapped_column(nullable=True)  # None = server default
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        Index("ix_tasks_user_created", "user_id", "created_at"),
        Index("ix_tasks_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    batch_id: Mapped[str | None] = mapped_column(String(32), index=True, nullable=True)

    title: Mapped[str] = mapped_column(String(200), default="")
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    prompt: Mapped[str] = mapped_column(Text)

    model_key: Mapped[str] = mapped_column(String(40))  # resolved registry key: local|claude|grok|demo
    resolved_model: Mapped[str] = mapped_column(String(120), default="")  # litellm model name
    lane: Mapped[str] = mapped_column(String(20))  # queue name: local|anthropic|xai
    private: Mapped[bool] = mapped_column(default=False)
    portal_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # saved login to read before answering
    browser: Mapped[bool] = mapped_column(default=False)  # run as a step-by-step browser task (browser_agent.py)

    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(default=0)
    completion_tokens: Mapped[int] = mapped_column(default=0)

    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)

    user: Mapped[User] = relationship()


STATUSES = ("queued", "running", "done", "failed", "cancelled")


class Automation(Base):
    """A task that runs by itself on a schedule. Each run creates an ordinary Task."""

    __tablename__ = "automations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    prompt: Mapped[str] = mapped_column(Text)
    system_prompt: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(40), default="auto")
    private: Mapped[bool] = mapped_column(default=False)
    portal_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # Portal credentials to sign in with
    browser: Mapped[bool] = mapped_column(default=False)  # each run drives a real browser

    frequency: Mapped[str] = mapped_column(String(10), default="daily")  # daily | weekly | monthly
    time_of_day: Mapped[str] = mapped_column(String(5), default="09:00")  # HH:MM, server local time
    weekday: Mapped[int | None] = mapped_column(nullable=True)  # 0 = Monday
    month_day: Mapped[int | None] = mapped_column(nullable=True)

    active: Mapped[bool] = mapped_column(default=True)  # False = paused
    next_run_at: Mapped[datetime | None] = mapped_column(nullable=True, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    last_task_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Skill(Base):
    """A saved set of instructions to reuse in tasks and automations."""

    __tablename__ = "skills"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(300), default="")
    instructions: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Portal(Base):
    """A website login kept in the encrypted vault. The password is stored encrypted."""

    __tablename__ = "portals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(500), default="")
    username: Mapped[str] = mapped_column(String(255), default="")
    password_enc: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Connector(Base):
    """Credentials for one outside app (QuickBooks, Gmail, ...). All fields are stored encrypted."""

    __tablename__ = "connectors"
    __table_args__ = (Index("ux_connector_user_key", "user_id", "key", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    key: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="disconnected")  # connected | needs_attention | disconnected
    data_enc: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
