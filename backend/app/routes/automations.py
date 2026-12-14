from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import bus
from ..auth import current_user
from ..db import get_db
from ..llm_router import resolve
from ..models import Automation, Portal, Task, User, utcnow
from ..schedule import compute_next, label
from ..scheduler import launch
from ..schemas import UTC
from .tasks import _check_quota, _portal_named_in

router = APIRouter(prefix="/automations", tags=["automations"])


class AutomationIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=50000)
    system_prompt: str = Field(default="", max_length=20000)
    model: str = "auto"
    private: bool = False
    portal_id: str | None = None
    browser: bool = False
    frequency: Literal["daily", "weekly", "monthly"] = "daily"
    time_of_day: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    weekday: int | None = Field(default=None, ge=0, le=6)
    month_day: int | None = Field(default=None, ge=1, le=31)
    active: bool = True


class AutomationPatch(BaseModel):
    active: bool | None = None


class AutomationOut(BaseModel):
    id: str
    name: str
    prompt: str
    system_prompt: str
    model: str
    private: bool
    portal_id: str | None
    browser: bool
    frequency: str
    time_of_day: str
    weekday: int | None
    month_day: int | None
    active: bool
    schedule_label: str
    next_run_at: UTC | None
    last_run_at: UTC | None
    last_task_id: str | None
    last_status: str | None  # status of the most recent run
    last_started_at: UTC | None
    last_finished_at: UTC | None


def _out(a: Automation, last: Task | None) -> AutomationOut:
    return AutomationOut(
        id=a.id, name=a.name, prompt=a.prompt, system_prompt=a.system_prompt, model=a.model, private=a.private,
        portal_id=a.portal_id, browser=a.browser,
        frequency=a.frequency, time_of_day=a.time_of_day, weekday=a.weekday, month_day=a.month_day, active=a.active,
        schedule_label=label(a.frequency, a.time_of_day, a.weekday, a.month_day),
        next_run_at=a.next_run_at if a.active else None, last_run_at=a.last_run_at, last_task_id=a.last_task_id,
        last_status=last.status if last else None,
        last_started_at=last.started_at if last else None, last_finished_at=last.finished_at if last else None,
    )


def _mine(db: Session, auto_id: str, user: User) -> Automation:
    a = db.get(Automation, auto_id)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Automation not found.")
    return a


def _validate_model(body: AutomationIn, user: User, db: Session) -> None:
    if body.portal_id:
        portal = db.get(Portal, body.portal_id)
        if not portal or portal.user_id != user.id:
            raise HTTPException(400, "That portal login no longer exists.")
    else:  # the instructions name a saved portal but none was picked: attach it
        body.portal_id = _portal_named_in(db, user, f"{body.name}\n{body.system_prompt}\n{body.prompt}")
    try:
        resolve(body.model, body.private)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


def _apply(a: Automation, body: AutomationIn) -> None:
    a.name, a.prompt, a.system_prompt = body.name.strip(), body.prompt, body.system_prompt
    a.model, a.private, a.frequency, a.time_of_day = body.model, body.private, body.frequency, body.time_of_day
    a.portal_id = body.portal_id or None
    a.browser = body.browser
    a.weekday = body.weekday if body.frequency == "weekly" else None
    a.month_day = body.month_day if body.frequency == "monthly" else None
    a.active = body.active
    a.next_run_at = compute_next(a.frequency, a.time_of_day, a.weekday, a.month_day, utcnow()) if a.active else None


@router.get("", response_model=list[AutomationOut])
def list_automations(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(select(Automation).where(Automation.user_id == user.id).order_by(Automation.created_at)).all()
    last = {t.id: t for t in db.scalars(select(Task).where(Task.id.in_([a.last_task_id for a in rows if a.last_task_id])))}
    return [_out(a, last.get(a.last_task_id)) for a in rows]


@router.post("", response_model=AutomationOut, status_code=201)
def create_automation(body: AutomationIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _validate_model(body, user, db)
    a = Automation(user_id=user.id)
    _apply(a, body)
    db.add(a)
    db.commit()
    return _out(a, None)


@router.put("/{auto_id}", response_model=AutomationOut)
def update_automation(auto_id: str, body: AutomationIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    a = _mine(db, auto_id, user)
    _validate_model(body, user, db)
    _apply(a, body)
    db.commit()
    return _out(a, db.get(Task, a.last_task_id) if a.last_task_id else None)


@router.patch("/{auto_id}", response_model=AutomationOut)
def pause_or_resume(auto_id: str, body: AutomationPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    a = _mine(db, auto_id, user)
    if body.active is not None:
        a.active = body.active
        a.next_run_at = compute_next(a.frequency, a.time_of_day, a.weekday, a.month_day, utcnow()) if a.active else None
    db.commit()
    return _out(a, db.get(Task, a.last_task_id) if a.last_task_id else None)


@router.post("/{auto_id}/run", response_model=AutomationOut)
def run_now(auto_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    a = _mine(db, auto_id, user)
    last = db.get(Task, a.last_task_id) if a.last_task_id else None
    if last and last.status in ("queued", "running"):
        raise HTTPException(409, f"This automation is already {last.status}. Wait for that run to finish.")
    _check_quota(db, user, 1)
    task, lane = launch(db, a)
    db.commit()
    if lane:
        bus.enqueue(lane, task.id)
    return _out(a, task)


@router.delete("/{auto_id}", status_code=204)
def delete_automation(auto_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(_mine(db, auto_id, user))  # past runs stay in Run history
    db.commit()
