import asyncio
import csv
import io
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, defer, joinedload
from starlette.concurrency import run_in_threadpool

from .. import bus
from ..auth import current_user
from ..config import get_settings
from ..db import SessionLocal, get_db
from ..llm_router import registry, resolve
from ..models import STATUSES, Portal, Task, User, new_id, utcnow
from ..schemas import BulkCreate, BulkOut, ModelOut, TaskCreate, TaskOut, TaskPage, TaskRow

router = APIRouter(tags=["tasks"])

FINAL = ("done", "failed", "cancelled")


# ---------- helpers ----------

def _conds(user: User, scope: str):
    """Admins can look at everyone's tasks with scope=all; everyone else only sees their own."""
    if user.role == "admin" and scope == "all":
        return []
    return [Task.user_id == user.id]


def _row(task: Task, cls=TaskRow):
    obj = cls.model_validate(task)
    obj.user_email = task.user.email
    return obj


def _get_task(db: Session, task_id: str, user: User) -> Task:
    task = db.scalar(select(Task).options(joinedload(Task.user)).where(Task.id == task_id))
    if not task or (task.user_id != user.id and user.role != "admin"):
        raise HTTPException(404, "Task not found.")
    return task


def _resolve(model: str, private: bool):
    try:
        return resolve(model, private)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


def _check_quota(db: Session, user: User, n: int) -> None:
    if user.role == "admin":
        return
    s = get_settings()
    limit = user.daily_limit if user.daily_limit is not None else s.default_daily_limit
    since = utcnow() - timedelta(hours=24)
    used = db.scalar(select(func.count()).select_from(Task).where(Task.user_id == user.id, Task.created_at >= since))
    if used + n > limit:
        raise HTTPException(429, f"Daily limit reached: {used} of {limit} tasks used in the last 24 hours.")
    active = db.scalar(
        select(func.count()).select_from(Task).where(Task.user_id == user.id, Task.status.in_(("queued", "running")))
    )
    if active + n > s.max_active_per_user:
        raise HTTPException(429, f"Too many tasks waiting ({active}). Wait for some to finish, then try again.")


def _enqueue(task: Task) -> None:
    bus.enqueue(task.lane, task.id)


def _enqueue_all(db: Session, tasks: list[Task]) -> None:
    failed = []
    for t in tasks:
        try:
            _enqueue(t)
        except Exception:
            failed.append(t.id)
    if failed:
        db.execute(
            update(Task).where(Task.id.in_(failed)).values(
                status="failed", error="Could not reach the task queue. Try again in a moment.", finished_at=utcnow()
            )
        )
        db.commit()
        for t in tasks:
            if t.id in failed:
                db.refresh(t)


def _portal_named_in(db: Session, user: User, text: str) -> str | None:
    """If the task names one of the user's saved portals (e.g. "portal credentials → my electric company"), use it.

    The longest matching name wins, so "City of Example Trash" beats a portal called "City".
    """
    low = text.lower()
    hits = [p for p in db.scalars(select(Portal).where(Portal.user_id == user.id))
            if len(p.name.strip()) >= 4 and p.name.strip().lower() in low]
    return max(hits, key=lambda p: len(p.name)).id if hits else None


def _title(prompt: str) -> str:
    one_line = " ".join(prompt.split())
    return one_line[:70] + ("…" if len(one_line) > 70 else "")


def _status_of(task_id: str) -> str | None:
    with SessionLocal() as db:
        return db.scalar(select(Task.status).where(Task.id == task_id))


def _safe_cell(value) -> str:
    """Stop spreadsheet apps from treating model output as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


# ---------- models & stats ----------

@router.get("/models", response_model=list[ModelOut])
def list_models(_: User = Depends(current_user)):
    out = [ModelOut(key="auto", label="Auto (best available)", lane="auto", available=True)]
    out += [ModelOut(key=m.key, label=m.label, lane=m.lane, available=m.available) for m in registry().values()]
    return out


@router.get("/stats")
def stats(
    scope: str = "mine",
    batch_id: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    conds = _conds(user, scope)
    if batch_id:
        conds.append(Task.batch_id == batch_id)
    counts = {s: 0 for s in STATUSES}
    for status, n in db.execute(select(Task.status, func.count()).where(*conds).group_by(Task.status)):
        counts[status] = n
    since = utcnow() - timedelta(hours=24)
    last_24h = db.scalar(select(func.count()).select_from(Task).where(*conds, Task.created_at >= since))
    p, c = db.execute(
        select(func.coalesce(func.sum(Task.prompt_tokens), 0), func.coalesce(func.sum(Task.completion_tokens), 0)).where(*conds)
    ).one()
    by_model = dict(db.execute(select(Task.model_key, func.count()).where(*conds).group_by(Task.model_key)).all())
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "last_24h": last_24h,
        "tokens": {"prompt": int(p), "completion": int(c)},
        "by_model": by_model,
    }


# ---------- create ----------

@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(body: TaskCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    spec = _resolve(body.model, body.private)
    _check_quota(db, user, 1)
    if body.portal_id:
        portal = db.get(Portal, body.portal_id)
        if not portal or portal.user_id != user.id:
            raise HTTPException(400, "That portal login no longer exists.")
    else:
        body.portal_id = _portal_named_in(db, user, f"{body.title}\n{body.system_prompt}\n{body.prompt}")
    task = Task(
        user_id=user.id,
        title=body.title.strip() or _title(body.prompt),
        system_prompt=body.system_prompt,
        prompt=body.prompt,
        model_key=spec.key,
        resolved_model=spec.litellm_model,
        lane=spec.lane,
        private=body.private,
        browser=body.browser,
        portal_id=body.portal_id,
    )
    db.add(task)
    db.commit()
    _enqueue_all(db, [task])
    return _row(task, TaskOut)


@router.post("/tasks/bulk", response_model=BulkOut, status_code=201)
def create_bulk(body: BulkCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = get_settings()
    prompts = [p.strip() for p in body.prompts if p and p.strip()]
    if not prompts:
        raise HTTPException(400, "Add at least one prompt.")
    if len(prompts) > s.max_bulk:
        raise HTTPException(400, f"You can add up to {s.max_bulk} prompts at a time. You added {len(prompts)}.")
    if any(len(p) > 50000 for p in prompts):
        raise HTTPException(400, "One of the prompts is longer than 50,000 characters.")
    spec = _resolve(body.model, body.private)
    _check_quota(db, user, len(prompts))

    batch_id = new_id()
    prefix = body.title_prefix.strip() or "Task"
    tasks = [
        Task(
            user_id=user.id,
            batch_id=batch_id,
            title=f"{prefix} {i}",
            system_prompt=body.system_prompt,
            prompt=p,
            model_key=spec.key,
            resolved_model=spec.litellm_model,
            lane=spec.lane,
            private=body.private,
        )
        for i, p in enumerate(prompts, 1)
    ]
    db.add_all(tasks)
    db.commit()
    _enqueue_all(db, tasks)
    return BulkOut(batch_id=batch_id, created=len(tasks))


# ---------- list & export ----------

def _filters(user, scope, status, q, batch_id):
    conds = _conds(user, scope)
    if status:
        if status not in STATUSES:
            raise HTTPException(400, "Unknown status.")
        conds.append(Task.status == status)
    if batch_id:
        conds.append(Task.batch_id == batch_id)
    if q:
        like = f"%{q.strip()}%"
        conds.append(or_(Task.title.ilike(like), Task.prompt.ilike(like)))
    return conds


@router.get("/tasks", response_model=TaskPage)
def list_tasks(
    status: str | None = None,
    q: str | None = None,
    scope: str = "mine",
    batch_id: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    conds = _filters(user, scope, status, q, batch_id)
    total = db.scalar(select(func.count()).select_from(Task).where(*conds))
    rows = db.scalars(
        select(Task)
        .options(joinedload(Task.user), defer(Task.result), defer(Task.prompt), defer(Task.system_prompt), defer(Task.error))
        .where(*conds)
        .order_by(Task.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return TaskPage(items=[_row(t) for t in rows], total=total)


@router.get("/tasks/export.csv")
def export_csv(
    status: str | None = None,
    q: str | None = None,
    scope: str = "mine",
    batch_id: str | None = None,
    user: User = Depends(current_user),
):
    conds = _filters(user, scope, status, q, batch_id)  # validated before streaming starts

    def rows():
        buf = io.StringIO()
        w = csv.writer(buf)

        def flush():
            data = buf.getvalue()
            buf.seek(0)
            buf.truncate(0)
            return data

        w.writerow(["Task ID", "Title", "Status", "Owner", "Model", "Prompt", "Result", "Error",
                    "Prompt tokens", "Completion tokens", "Created (UTC)", "Finished (UTC)"])
        yield "﻿" + flush()  # BOM so Excel reads UTF-8 correctly
        with SessionLocal() as db:
            stmt = (
                select(Task).options(joinedload(Task.user)).where(*conds)
                .order_by(Task.created_at).execution_options(yield_per=200)
            )
            for t in db.scalars(stmt):
                w.writerow([
                    t.id, _safe_cell(t.title), t.status, t.user.email, t.resolved_model,
                    _safe_cell(t.prompt), _safe_cell(t.result), _safe_cell(t.error),
                    t.prompt_tokens, t.completion_tokens,
                    t.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    t.finished_at.strftime("%Y-%m-%d %H:%M:%S") if t.finished_at else "",
                ])
                yield flush()

    return StreamingResponse(
        rows(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tasks.csv"'},
    )


# ---------- one task ----------

@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(task_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return _row(_get_task(db, task_id, user), TaskOut)


@router.get("/tasks/{task_id}/stream")
async def stream_task(task_id: str, user: User = Depends(current_user)):
    def _check():
        with SessionLocal() as db:
            _get_task(db, task_id, user)

    await run_in_threadpool(_check)  # 404 if missing or not yours

    async def gen():
        index = 0
        idle = 0.0
        while True:
            batch = bus.events_after(task_id, index)
            if batch:
                idle = 0.0
                for fields in batch:
                    index += 1
                    yield f"data: {json.dumps(fields)}\n\n"
                    if fields.get("t") in FINAL:
                        return
                continue
            await asyncio.sleep(0.15)
            idle += 0.15
            if idle >= 10:
                idle = 0.0
                status = await run_in_threadpool(_status_of, task_id)
                if status in FINAL and not bus.events_after(task_id, index):
                    yield f"data: {json.dumps({'t': status, 'd': ''})}\n\n"
                    return
                yield ": waiting\n\n"

    return StreamingResponse(
        gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    task = _get_task(db, task_id, user)
    was_queued = db.execute(
        update(Task).where(Task.id == task_id, Task.status == "queued")
        .values(status="cancelled", finished_at=utcnow())
    ).rowcount
    db.commit()
    if was_queued:
        bus.emit(task_id, t="cancelled", d="")
    elif task.status == "running":
        bus.request_cancel(task_id)  # the worker checks this flag while streaming
    db.refresh(task)
    return _row(task, TaskOut)


@router.post("/tasks/cancel-queued")
def cancel_queued(batch_id: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    conds = [Task.user_id == user.id, Task.status == "queued"]
    if batch_id:
        conds.append(Task.batch_id == batch_id)
    n = db.execute(update(Task).where(*conds).values(status="cancelled", finished_at=utcnow())).rowcount
    db.commit()
    return {"cancelled": n}
