"""Browser tasks: the model drives a real (hidden) Edge window, one step at a time.

Each step the model sees the page (address, title, some text, and a numbered list of the links,
buttons and boxes on it) and replies with ONE action as JSON: click, type, open a link, and so on.
The app does the action, takes a new look at the page, and asks again, until the model says "done".

Safety:
* The model never sees the saved password. It asks for {"action": "type_password"} and the app types it.
* Downloads are saved in downloads/<portal or "browser-tasks">/. An existing file is never overwritten.
* Buttons such as Pay, Delete, Place order are refused unless the task text asks for that action.
* Only public web addresses can be opened, and a run stops after MAX_STEPS steps.

Yields the same ("token", text) / ("usage", (in, out)) events as llm_router.stream, so the
worker treats a browser task like any other model call.
"""
import json
import logging
import os
import re
from typing import Iterator

from . import web_tools
from .llm_router import ModelSpec, stream

log = logging.getLogger("task-desk")

MAX_STEPS = 30
PAGE_TEXT_CHARS = 3500
RISKY = re.compile(
    r"\b(pay(?: now| bill| online)?|submit payment|make (?:a )?payment|delete|remove|cancel (?:service|account|order|subscription)"
    r"|close account|transfer|purchase|buy(?: now)?|place order|checkout|confirm order|unsubscribe|send money)\b",
    re.I,
)

SYSTEM = """You control a real web browser to complete the user's task. Each turn you get the current page and a
numbered list of the links, buttons and input boxes on it. Reply with ONE JSON object and nothing else:

{"action": "click", "id": 12}
{"action": "type", "id": 5, "text": "words to type"}
{"action": "type_username", "id": 5}       types the saved username into box 5
{"action": "type_password", "id": 6}       types the saved password into box 6 (you never see it)
{"action": "press", "key": "Enter"}
{"action": "select", "id": 9, "option": "visible option text"}
{"action": "goto", "url": "https://..."}
{"action": "scroll"}
{"action": "back"}
{"action": "wait"}
{"action": "done", "answer": "the final answer for the user"}

Rules:
- One action per reply. Use only ids from the CURRENT list.
- Clicking a download link saves the file automatically; you will see it listed under DOWNLOADS.
- When the task is complete, or cannot be done, reply with "done". In "answer", report exactly what you saw and did:
  the facts asked for, the files downloaded, or the exact error shown on screen.
- Never invent facts. Only report what appeared on the CURRENT page or under EARLIER PAGES.
- Do every step the task asks for, in order. Do not answer about a page you have not opened yet:
  open it first, then read it.
- If an action fails or the page does not change, try something different instead of repeating it."""

SNAPSHOT_JS = r"""
() => {
  const sel = 'a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=link], [role=tab], [role=menuitem], [onclick]';
  document.querySelectorAll('[data-kad]').forEach(e => e.removeAttribute('data-kad'));
  const out = [];
  let n = 0;
  for (const el of document.querySelectorAll(sel)) {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
    n += 1;
    if (n > 150) break;
    el.setAttribute('data-kad', String(n));
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    let label;
    if (tag === 'input' && type === 'password') {
      label = '(password box) ' + (el.getAttribute('placeholder') || '');
    } else {
      label = el.innerText || (tag === 'input' ? el.value : '') || el.getAttribute('aria-label') ||
              el.getAttribute('placeholder') || el.getAttribute('title') || el.getAttribute('name') || '';
    }
    label = label.replace(/\s+/g, ' ').trim().slice(0, 80);
    let opts = '';
    if (tag === 'select') opts = Array.from(el.options).slice(0, 12).map(o => o.text.trim()).join(' | ');
    out.push({id: n, tag, type, label, opts});
  }
  return out;
}
"""


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip() or "download"


def _parse_action(text: str) -> dict | None:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start = text.find("{")
    while start != -1:
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[start:])
            if isinstance(obj, dict) and "action" in obj:
                return obj
        except ValueError:
            pass
        start = text.find("{", start + 1)
    return None


def _ask(spec: ModelSpec, message: str, usage: list[int]) -> str:
    if "qwen3" in spec.litellm_model.lower():
        message += "\n/no_think"  # qwen3: skip the long reasoning pass, answer straight away
    parts = []
    # One action is a short JSON reply; the page summary needs a bigger window than Ollama's default.
    for kind, payload in stream(spec, SYSTEM, message, max_tokens=700, num_ctx=16384):
        if kind == "token":
            parts.append(payload)
        elif kind == "usage":
            usage[0] += payload[0]
            usage[1] += payload[1]
    return "".join(parts)


def _portal(portal_id: str | None) -> dict | None:
    if not portal_id:
        return None
    from .db import SessionLocal
    from .models import Portal
    from .vault import decrypt

    with SessionLocal() as db:
        p = db.get(Portal, portal_id)
        if not p:
            return None
        try:
            password = decrypt(p.password_enc) if p.password_enc else ""
        except Exception:
            password = ""
        return {"name": p.name, "url": p.url.strip(), "user": p.username, "password": password}


def run(spec: ModelSpec, system_prompt: str, prompt: str, portal_id: str | None) -> Iterator[tuple]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        yield ("token", "Browser tasks need the Playwright package (pip install playwright). Nothing was done.")
        yield ("usage", (0, 0))
        return

    task = (system_prompt.strip() + "\n\n" + prompt).strip() if system_prompt.strip() not in prompt else prompt
    portal = _portal(portal_id)
    start = portal["url"] if portal and portal["url"] else (web_tools.URL_RE.findall(task) or [""])[0].rstrip(".,;")
    folder = web_tools.bills_folder(portal["name"]) if portal else web_tools.bills_folder("browser-tasks")
    usage = [0, 0]
    history: list[str] = []
    pending: list = []
    saved: list[str] = []
    answer = ""
    checked = False  # "done" is accepted only after one self-check
    local = spec.lane == "local"
    seen: list[str] = []  # short notes of each page's text, so the final answer can use earlier pages

    def on_download(dl):
        if dl not in pending:  # the same download can be reported by the page and the context
            pending.append(dl)

    def save_downloads() -> None:
        while pending:
            dl = pending.pop(0)
            os.makedirs(folder, exist_ok=True)
            target = os.path.join(folder, _safe(dl.suggested_filename))
            if os.path.exists(target):
                history.append(f"download {os.path.basename(target)}: already in the folder, not overwritten")
                try:
                    dl.cancel()
                except Exception:
                    pass
                continue
            try:
                dl.save_as(target)
                saved.append(os.path.basename(target))
                history.append(f"downloaded {os.path.basename(target)}")
            except Exception as exc:
                history.append(f"download failed: {type(exc).__name__}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            ctx = browser.new_context(user_agent=web_tools.EDGE_UA, viewport={"width": 1280, "height": 900},
                                      accept_downloads=True)
            ctx.on("page", lambda p: p.on("download", on_download))
            page = ctx.new_page()
            page.on("download", on_download)

            if start:
                if not web_tools._is_public(start):
                    yield ("token", f"Can only open public web addresses; {start} is not one. Nothing was done.")
                    yield ("usage", (0, 0))
                    return
                yield ("token", f"▸ Opening {start}\n")
                page.goto(start, wait_until="domcontentloaded", timeout=45000)
                web_tools.dismiss_cookies(page)
                if portal and portal["password"]:
                    signed = web_tools.browser_sign_in(page, portal["user"], portal["password"])
                    if signed["no_form"]:
                        note = "no sign-in form found on the start page; the model can look for it"
                    elif signed["still_login"]:
                        note = "sign-in FAILED, the password box is still showing" + (
                            f" (on screen: {' | '.join(signed['alerts'])})" if signed["alerts"] else "")
                    else:
                        note = f"signed in as {portal['user']}"
                    history.append(f"automatic sign-in to {portal['name']}: {note}")
                    yield ("token", f"▸ Sign-in to {portal['name']}: {note}\n")

            for step in range(1, MAX_STEPS + 1):
                if len(ctx.pages) > 1 and ctx.pages[-1] is not page:  # a click opened a new tab
                    tab = ctx.pages[-1]
                    pdf = None
                    try:
                        tab.wait_for_load_state("domcontentloaded", timeout=20000)
                        resp = ctx.request.get(tab.url, timeout=60000)
                        if resp.body()[:5] == b"%PDF-" or "pdf" in resp.headers.get("content-type", ""):
                            pdf = resp.body()
                    except Exception:
                        pass
                    if pdf is not None:  # the tab only shows a PDF: save it as a file and stay on this page
                        os.makedirs(folder, exist_ok=True)
                        name = _safe(tab.url.rsplit("/", 1)[-1].split("?")[0].rsplit(".", 1)[0] or "document")
                        stamp = re.sub(r"\D", "-", (re.search(r"date=([\d/.-]+)", tab.url) or [None, ""])[1]).strip("-")
                        name = f"{name}{'_' + stamp if stamp else ''}.pdf"
                        target = os.path.join(folder, name)
                        try:
                            with open(target, "xb") as fh:  # "x": never replaces an existing file
                                fh.write(pdf)
                            saved.append(name)
                            history.append(f"saved the PDF that opened in a new tab as {name}")
                        except FileExistsError:
                            history.append(f"PDF tab {name}: already in the folder, not overwritten")
                        tab.close()
                    else:
                        page = tab  # a normal page opened in a new tab: follow it
                save_downloads()
                try:
                    elements = page.evaluate(SNAPSHOT_JS)
                    text = web_tools._squash(page.inner_text("body"))[:PAGE_TEXT_CHARS // (2 if local else 1)]
                    if local:
                        elements = elements[:80]  # keep the prompt small for a model running on the Mac
                except Exception:
                    page.wait_for_timeout(2000)
                    elements, text = [], ""
                note = f"{page.url}\n{text[:800]}"
                if text and (not seen or not seen[-1].startswith(page.url + "\n")):
                    seen.append(note)
                earlier = "\n\n".join(seen[-5:-1]) if len(seen) > 1 else "none"
                lines = "\n".join(
                    f"[{e['id']}] {e['tag']}{'/' + e['type'] if e['type'] else ''}: {e['label']}"
                    + (f"  options: {e['opts']}" if e["opts"] else "")
                    for e in elements
                )
                message = (
                    f"TASK:\n{task}\n\n"
                    f"STEP {step} of {MAX_STEPS}. Current page: {page.url}\nTitle: {page.title()}\n\n"
                    f"PAGE TEXT (start):\n{text}\n\nINTERACTIVE ELEMENTS:\n{lines or '(none found)'}\n\n"
                    f"EARLIER PAGES (start of their text):\n{earlier}\n\n"
                    f"DOWNLOADS SO FAR: {', '.join(saved) if saved else 'none'}\n\n"
                    f"ACTIONS SO FAR:\n" + ("\n".join(f"- {h}" for h in history[-12:]) or "- none") +
                    "\n\nReply with one JSON action."
                )
                reply = _ask(spec, message, usage)
                act = _parse_action(reply)
                if not act:
                    history.append("your last reply was not a valid JSON action")
                    continue
                kind = str(act.get("action", "")).lower()
                if kind == "done":
                    answer = str(act.get("answer", "")).strip()
                    if checked:
                        break
                    # Models like to finish early and guess the rest. Make it check once against the task.
                    checked = True
                    history.append(
                        "You said done. CHECK: compare every step of the TASK with ACTIONS SO FAR. If a step "
                        "(click, open, type, download...) has not actually been done, do it now with one action. "
                        "Report only facts that appeared on pages you have seen. If everything is done, reply done again."
                    )
                    yield ("token", "▸ Checking that every step of the task was really done\n")
                    continue

                by_id = {e["id"]: e for e in elements}
                el = by_id.get(int(act["id"])) if str(act.get("id", "")).isdigit() else None
                loc = page.locator(f'[data-kad="{act.get("id")}"]').first
                label = el["label"] if el else ""
                desc = f"{kind} {('[' + str(act.get('id')) + '] ' + label) if el else ''}".strip()
                try:
                    if kind in ("click", "type", "type_username", "type_password", "select") and not el:
                        raise ValueError(f"there is no element {act.get('id')} on this page")
                    if kind == "click":
                        if RISKY.search(label) and not RISKY.search(task):
                            raise PermissionError(f"'{label}' looks like a risky action (payment/delete/order) "
                                                  "that the task did not ask for, so it was blocked")
                        loc.click(timeout=10000)
                    elif kind == "type":
                        loc.fill(str(act.get("text", "")), timeout=10000)
                        desc = f"type into [{act['id']}] {label}: {str(act.get('text', ''))[:60]!r}"
                    elif kind == "type_username":
                        if not portal:
                            raise ValueError("no saved login is attached to this task")
                        loc.fill(portal["user"], timeout=10000)
                    elif kind == "type_password":
                        if not portal or not portal["password"]:
                            raise ValueError("no saved password is attached to this task")
                        loc.fill(portal["password"], timeout=10000)
                        desc = f"type the saved password into [{act['id']}]"
                    elif kind == "press":
                        page.keyboard.press(str(act.get("key", "Enter")))
                        desc = f"press {act.get('key', 'Enter')}"
                    elif kind == "select":
                        loc.select_option(label=str(act.get("option", "")), timeout=10000)
                        desc = f"select {act.get('option')!r} in [{act['id']}] {label}"
                    elif kind == "goto":
                        url = str(act.get("url", ""))
                        if not web_tools._is_public(url):
                            raise PermissionError(f"{url} is not a public web address")
                        page.goto(url, wait_until="domcontentloaded", timeout=45000)
                        desc = f"open {url}"
                    elif kind == "scroll":
                        page.mouse.wheel(0, 800)
                    elif kind == "back":
                        page.go_back(timeout=15000)
                    elif kind == "wait":
                        page.wait_for_timeout(3000)
                    else:
                        raise ValueError(f"unknown action {kind!r}")
                    try:
                        page.wait_for_load_state("domcontentloaded", timeout=15000)
                    except Exception:
                        pass
                    page.wait_for_timeout(1500)
                    history.append(f"{desc} -> ok (now at {page.url})")
                    yield ("token", f"▸ Step {step}: {desc}\n")
                except Exception as exc:
                    reason = str(exc).split("\n")[0][:160]
                    history.append(f"{desc} -> FAILED: {reason}")
                    yield ("token", f"▸ Step {step}: {desc} — failed: {reason}\n")
                if len(history) >= 3 and history[-1] == history[-2] == history[-3]:
                    history.append("you repeated the same action 3 times with the same result; do something else or finish")
            else:
                answer = (f"Stopped after {MAX_STEPS} steps without finishing. Last page: {page.url}. "
                          "Try splitting the task into smaller steps.")
            save_downloads()
        except Exception as exc:
            log.info("Browser task failed: %s", exc)
            answer = answer or f"The browser task stopped with an error: {type(exc).__name__}: {str(exc)[:200]}"
        finally:
            browser.close()

    out = "\n" + (answer or "Finished, but the model gave no summary.")
    if saved:
        out += f"\n\nFiles saved in {folder}:\n" + "\n".join(f"- {n}" for n in saved)
    yield ("token", out)
    yield ("usage", (usage[0], usage[1]))
