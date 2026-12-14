import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import timedelta

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from starlette.concurrency import run_in_threadpool

from . import bus
from .auth import hash_password
from .config import get_settings
from .db import Base, SessionLocal, engine
from .models import Task, User, utcnow
from . import scheduler
from .routes import admin, auth, automations, connectors, portals, skills, tasks, users

log = logging.getLogger("task-desk")


def init_db() -> None:
    s = get_settings()
    for attempt in range(30):  # the database may still be starting
        try:
            Base.metadata.create_all(engine)
            break
        except Exception as exc:
            if attempt == 29:
                raise
            log.warning("Waiting for database: %s", exc)
            time.sleep(1)

    from sqlalchemy import inspect, text
    insp = inspect(engine)
    for table, col, ddl in (
        ("tasks", "portal_id", "VARCHAR(32)"), ("automations", "portal_id", "VARCHAR(32)"),
        ("tasks", "browser", "BOOLEAN NOT NULL DEFAULT 0"), ("automations", "browser", "BOOLEAN NOT NULL DEFAULT 0"),
    ):
        if col not in {c["name"] for c in insp.get_columns(table)}:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))

    with SessionLocal() as db:
        email = s.admin_email.strip().lower()
        if not db.scalar(select(User).where(User.email == email)):
            db.add(User(email=email, name="Admin", role="admin", password_hash=hash_password(s.admin_password)))
            db.commit()
            log.info("Created admin account %s", email)

    if s.secret_key == "dev-only-change-me":
        log.warning("SECRET_KEY is the development default. Set a long random value before real use.")


def fail_stale_tasks() -> None:
    """A worker that crashed mid-task leaves it 'running' forever. Mark those failed."""
    s = get_settings()
    cutoff = utcnow() - timedelta(seconds=s.task_timeout_s * 2 + 120)
    with SessionLocal() as db:
        db.execute(
            update(Task)
            .where(Task.status == "running", Task.started_at < cutoff)
            .values(status="failed", error="The worker stopped before finishing this task.", finished_at=utcnow())
        )
        db.commit()


async def _reaper() -> None:
    while True:
        await asyncio.sleep(60)
        try:
            await run_in_threadpool(fail_stale_tasks)
            bus.sweep_events()
        except Exception:
            log.exception("Stale task cleanup failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await run_in_threadpool(init_db)
    await run_in_threadpool(bus.requeue_pending)
    bus.start_workers()
    scheduler.start()
    reaper = asyncio.create_task(_reaper())
    yield
    reaper.cancel()


app = FastAPI(title="karmaAutoDesk", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

for module in (auth, users, tasks, admin, automations, skills, portals, connectors):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"ok": True}


# Serve the built web app (frontend/dist) from this same process, so no web server is needed.
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            from fastapi import HTTPException
            raise HTTPException(404, "Not found")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
