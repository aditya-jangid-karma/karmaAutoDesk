"""In-process task queue, live event buffer and cancel flags.

Replaces Redis + RQ so the whole app runs as one Python process with nothing else installed.

* One queue per lane (local / anthropic / xai). Each lane has N worker threads, where N is
  LOCAL_CONCURRENCY / ANTHROPIC_CONCURRENCY / XAI_CONCURRENCY. N = how many tasks can call
  that provider at once; the rest wait in line.
* Live output is kept in memory per task, so the browser can stream it. The final text is
  always saved to the database by the worker.
* Queued work is held in memory only. On start-up, tasks still marked "queued" in the
  database are put back in line (see requeue_pending), so a restart loses nothing.
"""
import logging
import queue
import threading
import time

from .config import get_settings

log = logging.getLogger("task-desk")

LANES = ("local", "anthropic", "xai", "setup")
EVENT_TTL_S = 3600

_queues: dict[str, queue.Queue] = {lane: queue.Queue() for lane in LANES}
_threads: dict[str, list[threading.Thread]] = {lane: [] for lane in LANES}
_lock = threading.Lock()
_events: dict[str, list[dict]] = {}
_finished_at: dict[str, float] = {}
_cancel: set[str] = set()
_started = False


# ---------- queue ----------

def enqueue(lane: str, task_id: str) -> None:
    _queues[lane].put(task_id)


def lane_stats() -> dict:
    return {
        lane: {"waiting": _queues[lane].qsize(), "workers": sum(t.is_alive() for t in _threads[lane])}
        for lane in LANES
    }


def _loop(lane: str) -> None:
    from .worker import run_task  # imported late: worker imports this module

    q = _queues[lane]
    while True:
        task_id = q.get()
        try:
            run_task(task_id)
        except Exception:
            log.exception("Worker crashed on task %s", task_id)


def start_workers() -> None:
    global _started
    if _started:
        return
    _started = True
    s = get_settings()
    plan = {"local": s.local_concurrency, "anthropic": s.anthropic_concurrency, "xai": s.xai_concurrency, "setup": s.setup_concurrency}
    for lane, n in plan.items():
        for i in range(max(1, n)):
            t = threading.Thread(target=_loop, args=(lane,), name=f"{lane}-{i}", daemon=True)
            t.start()
            _threads[lane].append(t)
    log.info("Workers running: %s", plan)


def requeue_pending() -> None:
    """After a restart: put 'queued' tasks back in line and fail ones that were mid-run."""
    from sqlalchemy import select, update

    from .db import SessionLocal
    from .models import Task, utcnow

    with SessionLocal() as db:
        db.execute(
            update(Task).where(Task.status == "running")
            .values(status="failed", error="The app was restarted before this task finished.", finished_at=utcnow())
        )
        db.commit()
        rows = db.execute(select(Task.id, Task.lane).where(Task.status == "queued").order_by(Task.created_at)).all()
    for task_id, lane in rows:
        if lane in _queues:
            enqueue(lane, task_id)
    if rows:
        log.info("Re-queued %d waiting tasks", len(rows))


# ---------- live events ----------

def emit(task_id: str, **fields) -> None:
    with _lock:
        _events.setdefault(task_id, []).append(fields)
        if fields.get("t") in ("done", "failed", "cancelled"):
            _finished_at[task_id] = time.monotonic()


def events_after(task_id: str, index: int) -> list[dict]:
    with _lock:
        return _events.get(task_id, [])[index:]


def sweep_events() -> None:
    """Drop the buffers of tasks that finished a while ago (the result is in the database)."""
    cutoff = time.monotonic() - EVENT_TTL_S
    with _lock:
        for task_id in [k for k, v in _finished_at.items() if v < cutoff]:
            _events.pop(task_id, None)
            _finished_at.pop(task_id, None)


# ---------- cancel flags ----------

def request_cancel(task_id: str) -> None:
    with _lock:
        _cancel.add(task_id)


def is_cancelled(task_id: str) -> bool:
    return task_id in _cancel


def clear_cancel(task_id: str) -> None:
    with _lock:
        _cancel.discard(task_id)
