"""The job that workers run. One call = one task.

Output is streamed token by token into the in-memory event buffer (so the browser can show it
live) and the final text is saved to the database.
"""
import time

from sqlalchemy import update

from .config import get_settings
from .db import SessionLocal
from . import browser_agent, web_tools
from .llm_router import DEMO_MODEL, registry, stream
from .models import Task, utcnow
from . import bus


def run_task(task_id: str) -> None:
    # Claim the task. If it was cancelled while queued, this matches nothing and we stop.
    with SessionLocal() as db:
        claimed = db.execute(
            update(Task)
            .where(Task.id == task_id, Task.status == "queued")
            .values(status="running", started_at=utcnow())
        ).rowcount
        db.commit()
        if not claimed:
            return
        task = db.get(Task, task_id)
        spec = registry().get(task.model_key)
        system_prompt, prompt = task.system_prompt, task.prompt
        portal_id = task.portal_id
        use_browser = task.browser

    parts: list[str] = []
    tokens = (0, 0)
    status, error = "done", None
    last_cancel_check = time.monotonic()

    try:
        if spec is None:
            raise RuntimeError(f"Model '{task.model_key}' is no longer configured.")
        if portal_id:
            # Fill [URL], [USER ID], [PASSWORD], [NAMING FORMAT] from the chosen Portal credentials.
            values = web_tools.portal_placeholders(portal_id)
            prompt = web_tools.fill_placeholders(prompt, values)
            system_prompt = web_tools.fill_placeholders(system_prompt, values)
        if use_browser and spec.litellm_model != DEMO_MODEL:
            # The model drives a real browser step by step (browser_agent.py).
            source = browser_agent.run(spec, system_prompt, prompt, portal_id)
        else:
            if get_settings().enable_web_tools and not portal_id and spec.litellm_model != DEMO_MODEL:
                prompt = web_tools.augment(prompt)
            if portal_id and spec.litellm_model != DEMO_MODEL:
                prompt = web_tools.portal_augment(prompt, portal_id, task_text=f"{system_prompt}\n{prompt}")
            source = stream(spec, system_prompt, prompt)
        for kind, payload in source:
            if kind == "token":
                parts.append(payload)
                bus.emit(task_id, t="token", d=payload)
                if time.monotonic() - last_cancel_check > 0.5:
                    last_cancel_check = time.monotonic()
                    if bus.is_cancelled(task_id):
                        status = "cancelled"
                        source.close()  # stops a browser task and closes its browser now
                        break
            elif kind == "usage":
                tokens = payload
    except Exception as exc:  # includes provider timeouts
        status = "failed"
        error = f"{type(exc).__name__}: {exc}"[:2000]

    with SessionLocal() as db:
        db.execute(
            update(Task)
            .where(Task.id == task_id)
            .values(
                status=status,
                result="".join(parts),
                error=error,
                prompt_tokens=tokens[0],
                completion_tokens=tokens[1],
                finished_at=utcnow(),
            )
        )
        db.commit()

    bus.emit(task_id, t=status, d=error or "")  # terminal event: done | failed | cancelled
    bus.clear_cancel(task_id)
