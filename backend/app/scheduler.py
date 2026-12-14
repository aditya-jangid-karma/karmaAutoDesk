"""Runs automations when they are due. One background thread, checks every 15 seconds.

If the app was off when a run was due, it runs once as soon as the app starts (no pile-up of missed runs).
"""
import logging
import threading
import time

from sqlalchemy import select

from . import bus
from .db import SessionLocal
from .llm_router import resolve
from .models import Automation, Task, utcnow
from .schedule import compute_next

log = logging.getLogger("task-desk")


def launch(db, a: Automation) -> Task:
    """Create and queue one run of an automation. The caller commits."""
    try:
        spec = resolve(a.model, a.private)
        task = Task(user_id=a.user_id, title=a.name, system_prompt=a.system_prompt, prompt=a.prompt,
                    model_key=spec.key, resolved_model=spec.litellm_model, lane=spec.lane, private=a.private, portal_id=a.portal_id, browser=a.browser)
        db.add(task)
        db.flush()
        bus_lane = spec.lane
    except ValueError as exc:  # model switched off or key removed
        task = Task(user_id=a.user_id, title=a.name, system_prompt=a.system_prompt, prompt=a.prompt,
                    model_key=a.model, lane="local", status="failed", error=str(exc), finished_at=utcnow())
        db.add(task)
        db.flush()
        bus_lane = None
    a.last_run_at = utcnow()
    a.last_task_id = task.id
    return task, bus_lane


def run_due() -> int:
    now = utcnow()
    n = 0
    with SessionLocal() as db:
        due = db.scalars(select(Automation).where(Automation.active.is_(True), Automation.next_run_at <= now)).all()
        launched = []
        for a in due:
            task, lane = launch(db, a)
            a.next_run_at = compute_next(a.frequency, a.time_of_day, a.weekday, a.month_day, now)
            launched.append((task.id, lane))
            n += 1
        db.commit()
    for task_id, lane in launched:
        if lane:
            bus.enqueue(lane, task_id)
    return n


def _loop() -> None:
    while True:
        time.sleep(15)
        try:
            run_due()
        except Exception:
            log.exception("Scheduler pass failed")


def start() -> None:
    threading.Thread(target=_loop, name="scheduler", daemon=True).start()
