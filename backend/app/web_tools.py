"""Live data for tasks. A language model can't open web pages, so before it answers we fetch what
the prompt needs and hand it over as context. All free, open and key-less:

* Weather / forecast  -> Open-Meteo (open-meteo.com), place found by its geocoder
* Links in the prompt -> the page is downloaded and reduced to plain text
* "Search / latest / news" -> DuckDuckGo results via the open-source `ddgs` package (optional)

Every tool fails soft: if it can't get data, the task still runs without it.
"""
import ipaddress
import json
import logging
import re
import socket
import http.cookiejar
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

log = logging.getLogger("task-desk")

TIMEOUT_S = 15
MAX_PAGE_CHARS = 12000
UA = "Mozilla/5.0 (compatible; karmaAutoDesk/1.0)"

WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers",
    82: "violent rain showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


# ---------- helpers ----------

def _get(url: str, accept: str = "*/*") -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return r.read(2_000_000), r.headers.get_content_charset() or "utf-8"


def _json(url: str) -> dict:
    body, _ = _get(url, "application/json")
    return json.loads(body)


def _is_public(url: str) -> bool:
    """Only fetch public web addresses, never this machine or the local network."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
    except Exception:
        return False
    return True


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "nav", "footer", "form"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        if tag in ("p", "div", "li", "br", "h1", "h2", "h3", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.depth and data.strip():
            self.parts.append(data.strip() + " ")


def _squash(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _page_text(url: str) -> str:
    body, charset = _get(url, "text/html,application/xhtml+xml,text/plain")
    html = body.decode(charset, errors="replace")
    p = _Text()
    p.feed(html)
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    # Menus and language lists are short lines; real content is in longer ones.
    lines = [ln for ln in text.split("\n") if len(ln.strip()) >= 40]
    if sum(map(len, lines)) > 100:
        text = "\n".join(lines)
    return text[:MAX_PAGE_CHARS]


# ---------- weather ----------

WEATHER_WORDS = re.compile(r"\b(weather|forecast|temperature|rain(?:fall)?|humidity|climate)\b", re.I)


def _weather_place(prompt: str) -> str | None:
    m = re.search(r"/(?:[a-z]{2})/(?:[a-z]{2})/([a-z0-9-]+)/", prompt, re.I)  # accuweather.com/en/in/surat/...
    if m:
        return m.group(1).replace("-", " ")
    m = re.search(r"\b(?:in|for|of|at|near)\s+([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,2})", prompt)
    if m:
        return m.group(1)
    m = re.search(r"\b([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,2})\s+(?:weather|forecast)\b", prompt)
    return m.group(1) if m else None


def weather_context(prompt: str) -> str | None:
    if not WEATHER_WORDS.search(prompt):
        return None
    place = _weather_place(prompt)
    if not place:
        return None
    geo = _json("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + urllib.parse.quote(place))
    hit = (geo.get("results") or [None])[0]
    if not hit:
        return None
    q = urllib.parse.urlencode({
        "latitude": hit["latitude"], "longitude": hit["longitude"], "timezone": "auto", "forecast_days": 7,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max",
    })
    w = _json("https://api.open-meteo.com/v1/forecast?" + q)
    c, d = w["current"], w["daily"]
    name = ", ".join(x for x in (hit.get("name"), hit.get("admin1"), hit.get("country")) if x)
    lines = [
        f"Weather for {name} (source: Open-Meteo, local time {c['time'].replace('T', ' ')}):",
        f"Now: {WMO.get(c['weather_code'], 'unknown')}, {c['temperature_2m']}°C (feels like {c['apparent_temperature']}°C), "
        f"humidity {c['relative_humidity_2m']}%, wind {c['wind_speed_10m']} km/h, precipitation {c['precipitation']} mm.",
        "7-day forecast:",
    ]
    for i, day in enumerate(d["time"]):
        lines.append(
            f"- {day}: {WMO.get(d['weather_code'][i], 'unknown')}, {d['temperature_2m_min'][i]}–{d['temperature_2m_max'][i]}°C, "
            f"rain {d['precipitation_sum'][i]} mm ({d['precipitation_probability_max'][i]}% chance)"
        )
    return "\n".join(lines)


# ---------- links and search ----------

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
SEARCH_WORDS = re.compile(r"\b(search|latest|news|recent|today|current|price of|who won|score|stock)\b", re.I)


def link_context(prompt: str) -> str | None:
    out = []
    for url in dict.fromkeys(URL_RE.findall(prompt)).keys():
        url = url.rstrip(".,;")
        if not _is_public(url):
            continue
        try:
            text = _page_text(url)
        except Exception as exc:
            log.info("Could not read %s: %s", url, exc)
            continue
        if len(text) > 100:  # JavaScript-only pages come back nearly empty
            out.append(f"Content of {url}:\n{text}")
    return "\n\n".join(out) or None


def search_context(prompt: str) -> str | None:
    if not SEARCH_WORDS.search(prompt):
        return None
    try:
        from ddgs import DDGS
    except ImportError:
        return None
    query = URL_RE.sub("", prompt).strip()[:200]
    results = DDGS().text(query, max_results=5)
    if not results:
        return None
    lines = ["Web search results (source: DuckDuckGo):"]
    for r in results:
        lines.append(f"- {r.get('title')}: {r.get('body')} ({r.get('href')})")
    return "\n".join(lines)


# ---------- portal login ----------

class _Forms(HTMLParser):
    """Collects every <form> with its inputs, so we can find the sign-in form."""

    def __init__(self):
        super().__init__()
        self.forms: list[dict] = []
        self.cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.cur = {"action": a.get("action") or "", "method": (a.get("method") or "get").lower(), "inputs": []}
            self.forms.append(self.cur)
        elif tag == "input" and self.cur is not None and a.get("name"):
            self.cur["inputs"].append({"name": a["name"], "type": (a.get("type") or "text").lower(), "value": a.get("value") or ""})

    def handle_endtag(self, tag):
        if tag == "form":
            self.cur = None


def _login_form(html: str):
    p = _Forms()
    p.feed(html)
    for f in p.forms:
        if any(i["type"] == "password" for i in f["inputs"]):
            return f
    return None


EDGE_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0")


# ---------- bill downloads ----------

DEFAULT_BILL_NAME = "Bill_YYYY-MM-DD_AccountNo.pdf"
MAX_BILLS = 60
_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def wants_bills(text: str) -> bool:
    return bool(re.search(r"download", text, re.I) and re.search(r"\b(bills?|statements?|invoices?)\b", text, re.I))


def _doc_word(text: str) -> str:
    """Which kind of document the task is about: Bill, Statement or Invoice."""
    for word in ("bill", "statement", "invoice"):
        if re.search(rf"\b{word}s?\b", text, re.I):
            return word.capitalize()
    return "Bill"


def bill_name_pattern(text: str) -> str:
    """The naming format written after 'Save each bill as:' if it's a real one, else the default."""
    m = re.search(r"save (?:each|every|the)? ?(?:bills?|statements?|invoices?) as:?\s*`?([^\s`]+)", text, re.I)
    p = m.group(1) if m else ""
    if not p or p.startswith("[") or not re.search(r"YYYY|AccountNo|\{", p):
        return DEFAULT_BILL_NAME.replace("Bill", _doc_word(text), 1)
    return p if p.lower().endswith(".pdf") else p + ".pdf"


def _click_and_capture(page, el, target: str) -> str:
    """Click something that should produce a PDF and save it to `target`.

    Handles both kinds of site: a real file download, and a PDF that opens in a new tab
    (fetched again with the same signed-in session). Returns "saved" or a reason.
    """
    import os

    ctx = page.context
    before = len(ctx.pages)
    try:
        with page.expect_download(timeout=15000) as dl:
            el.click(timeout=10000)
        if os.path.exists(target):  # never replace a file that is already there
            return "a file with this name already exists, not overwritten"
        dl.value.save_as(target)
        return "saved"
    except Exception:
        pass  # no download event: look for a new tab showing the PDF
    page.wait_for_timeout(2000)
    if len(ctx.pages) > before:
        tab = ctx.pages[-1]
        try:
            tab.wait_for_load_state("domcontentloaded", timeout=20000)
        except Exception:
            pass
        try:
            resp = ctx.request.get(tab.url, timeout=60000)
            body = resp.body()
            if body[:5] == b"%PDF-" or "pdf" in resp.headers.get("content-type", ""):
                try:
                    with open(target, "xb") as fh:  # "x": fails instead of replacing an existing file
                        fh.write(body)
                except FileExistsError:
                    return "a file with this name already exists, not overwritten"
                return "saved"
            return f"the new tab was not a PDF ({resp.headers.get('content-type', 'unknown type')})"
        finally:
            tab.close()
    return "nothing was downloaded and no PDF tab opened"


def _bill_date(text: str) -> str:
    m = re.search(r"\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})\b", text)
    if m and m.group(1).lower() in _MONTHS:
        return f"{m.group(3)}-{_MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)  # 11/25/2026
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return ""


def _bill_filename(pattern: str, date: str, account: str, n: int) -> str:
    y, mth, d = (date.split("-") + ["", "", ""])[:3] if date else ("", "", "")
    name = (pattern.replace("YYYY", y or "unknown").replace("MM", mth or "00").replace("DD", d or "00")
            .replace("AccountNo", account or "account").replace("{n}", str(n)))
    if not date:
        name = name.replace(".pdf", f"_{n}.pdf")
    return re.sub(r'[<>:"/\\|?*]+', "_", name)


def bills_folder(portal_name: str) -> str:
    import os
    base = os.environ.get("BILLS_DIR") or os.path.abspath("downloads")
    return os.path.join(base, re.sub(r'[<>:"/\\|?*]+', "_", portal_name).strip() or "portal")


NAV = {
    "Bill": (r"view all billing history", r"billing (?:&|and) payment history", r"billing history", r"bill history"),
    "Statement": (r"^\s*(?:my )?statements?\s*$", r"print my statements", r"view (?:my )?statements?"),
    "Invoice": (r"^\s*(?:my )?invoices?\s*$", r"(?:pay and )?print my invoices", r"view (?:my )?invoices?"),
}
# Buttons that make one document (e.g. "Get Statement" opens today's statement as a PDF).
SINGLE_RX = re.compile(r"^\s*(?:get|print|view|download|open) (?:my )?(?:current |latest )?(?:statement|invoice|bill)s?\s*$", re.I)


def _single_buttons(page) -> int:
    """Mark visible 'Get Statement' / 'Print Invoice' style buttons with data-kad-doc=1..n and return n."""
    return page.evaluate(
        """(src) => {
          const rx = new RegExp(src, 'i');
          document.querySelectorAll('[data-kad-doc]').forEach(e => e.removeAttribute('data-kad-doc'));
          let n = 0;
          for (const el of document.querySelectorAll('a, button, input[type=button], input[type=submit]')) {
            const r = el.getBoundingClientRect();
            if (r.width < 2 || r.height < 2) continue;
            if (rx.test((el.innerText || el.value || '').trim())) el.setAttribute('data-kad-doc', String(++n));
          }
          return n;
        }""",
        SINGLE_RX.pattern,
    )


def _download_bills(page, folder: str, pattern: str, task_text: str = "") -> str:
    """From a logged-in page: open the bills / statements / invoices page, then save every PDF on it.

    Works with per-row 'Download' links and with single 'Get Statement' style buttons, whether the
    site sends a file or opens the PDF in a new tab. Never overwrites or deletes: an existing file is skipped.
    """
    import os

    word = _doc_word(task_text) if task_text else "Bill"
    dl_rx = re.compile(r"^\s*download(?: bill| statement| pdf| invoice)?\s*$", re.I)
    opened = False  # a dashboard often shows only the latest few bills, so always open the full history page
    routes = NAV[word] + tuple(rx for w, rxs in NAV.items() if w != word for rx in rxs)
    for rx in routes:
        if opened and (page.get_by_text(dl_rx).locator("visible=true").count() or _single_buttons(page)):
            break  # on a page with documents now
        link = page.get_by_text(re.compile(rx, re.I)).locator("visible=true").first
        if not link.count():
            continue
        try:
            page.keyboard.press("Escape")  # close survey / chat pop-ups that can cover the link
            link.click(timeout=10000)
        except Exception:
            try:
                link.evaluate("el => el.click()")  # a pop-up blocks the normal click: click the link directly
            except Exception:
                continue
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.wait_for_timeout(3000)
        opened = True
    body_text = page.inner_text("body")
    m = (re.search(r"Account(?: number| no\.?| #)?:?\s*(\d{4,})", body_text, re.I)
         or re.search(r"Account:[^\n|]{0,80}?\b(\d{4,})\b", body_text, re.I))  # "Account: (CITY OF X) - 12345"
    account = m.group(1) if m else ""
    os.makedirs(folder, exist_ok=True)
    saved, skipped, failed, used = [], [], [], set()

    def fetch(el, date: str, n: int) -> None:
        name = _bill_filename(pattern, date, account, n)
        if name in used:
            name = name.replace(".pdf", f"_{n}.pdf")
        used.add(name)
        target = os.path.join(folder, name)
        if os.path.exists(target):
            skipped.append(name)
            return
        try:
            res = _click_and_capture(page, el, target)
        except Exception as exc:
            res = type(exc).__name__
        (saved.append(name) if res == "saved" else failed.append(f"{name} ({res})"))
        page.wait_for_timeout(800)

    links = page.get_by_text(dl_rx).locator("visible=true")
    total = links.count()
    if total:  # one 'Download' link per row
        for i in range(min(total, MAX_BILLS)):
            el = links.nth(i)
            try:
                row = el.evaluate("el => (el.closest('tr, li, [role=row]') || el.parentElement).innerText")
            except Exception:
                row = ""
            fetch(el, _bill_date(row), i + 1)
    else:  # one 'Get Statement' style button that makes the current document (TRUX style)
        total = min(_single_buttons(page), 3)
        if total == 0:
            return (f"{word} download: no 'Download' links or 'Get {word}' buttons found on {page.url}. "
                    "Nothing downloaded.")
        for i in range(total):
            _single_buttons(page)  # re-mark: the page may have changed after the last click
            fields = " ".join(page.locator("input[type=text]:visible").evaluate_all("els => els.map(e => e.value)"))
            fetch(page.locator(f'[data-kad-doc="{i + 1}"]').first, _bill_date(fields) or _bill_date(page.url), i + 1)
    lines = [
        f"{word} download from {page.url}:",
        f"{word}s found on the page: {total}" + (f" (only the first {MAX_BILLS} were tried)" if total > MAX_BILLS else ""),
        f"Downloaded now: {len(saved)}",
        f"Already in the folder, skipped: {len(skipped)}",
        f"Failed: {len(failed)}" + (f" -> {'; '.join(failed)}" if failed else ""),
        f"Saved to folder: {folder}",
        f"Naming format used: {pattern}",
    ]
    if saved:
        lines.append("Files saved now: " + ", ".join(saved))
    if skipped:
        lines.append("Files already there: " + ", ".join(skipped))
    return "\n".join(lines)


def dismiss_cookies(page) -> None:
    """Cookie banners cover the page: decline them."""
    try:
        page.get_by_role("button", name=re.compile(r"^(reject( all)?|decline( all)?|deny)$", re.I)).first.click(timeout=4000)
        page.wait_for_timeout(1000)
    except Exception:
        pass


def browser_sign_in(page, user: str, password: str) -> dict:
    """On an opened page: find the sign-in form (clicking a 'Log In' button first if needed), fill it, submit.

    Returns {"no_form", "still_login", "alerts"}. The password is typed into the page only.
    """
    pw_box = page.locator("input[type=password]:visible").first
    page.wait_for_timeout(3000)
    dismiss_cookies(page)
    # Many sites show a "Log In" button first and only then the real sign-in form.
    if pw_box.count() == 0:
        # A "Log In" button, or a "session expired, log back in" page: find the way to the sign-in form.
        entry = page.get_by_text(re.compile(r"^\s*(log ?in|sign ?in|log ?back ?in|sign ?back ?in|login here)\s*$", re.I))
        entry = entry.locator("visible=true")
        if entry.count() == 0:
            entry = page.locator("a[href*='login' i]:visible, a[href*='signin' i]:visible, a[href*='sign-in' i]:visible")
        try:
            entry.last.click(timeout=5000)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)
            except Exception:
                pass
            page.wait_for_timeout(2000)
        except Exception:
            pass
    try:
        pw_box.wait_for(state="visible", timeout=25000)
    except Exception:
        return {"no_form": True, "still_login": True, "alerts": []}
    user_box = page.locator(
        "input:visible:not([type=password]):not([type=hidden]):not([type=checkbox]):not([type=radio])"
        ":not([type=submit]):not([type=button]):not([type=search])"
    ).first
    user_box.fill(user)
    pw_box.fill(password)
    btn = page.locator("button[type=submit]:visible, input[type=submit]:visible").first
    if btn.count() == 0:
        btn = page.get_by_role("button", name=re.compile(r"log ?in|sign ?in", re.I)).first
    btn.click()
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass
    page.wait_for_timeout(3000)
    still_login = page.locator("input[type=password]:visible").count() > 0
    alerts = [t.strip() for t in page.locator("[role=alert]:visible, .error:visible, .alert:visible").all_inner_texts()
              if t.strip()]
    return {"no_form": False, "still_login": still_login, "alerts": alerts}


def _browser_login(head: str, url: str, user: str, password: str, bills: dict | None = None) -> str | None:
    """Sign in with a real (hidden) Edge window, for sites whose login form is built by JavaScript.

    With `bills` ({"folder", "pattern"}), also downloads every bill after signing in.
    Returns a plain description of what happened, or None if Playwright / Edge isn't available.
    Only the outcome is reported to the model, never the password.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    facts = ""
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_context(user_agent=EDGE_UA, viewport={"width": 1280, "height": 900},
                                           accept_downloads=True).new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                signed = browser_sign_in(page, user, password)
                if signed["no_form"]:
                    return (f"{head}: opened the page in a real browser, but no password box appeared within 25 s "
                            f"(page title: {page.title()!r}). Login not attempted. Report exactly this; invent nothing.")
                still_login, alerts = signed["still_login"], signed["alerts"]
                body = _squash(page.inner_text("body"))[:MAX_PAGE_CHARS // 2 if bills else MAX_PAGE_CHARS]
                facts = (
                    f"{head}. Real-browser login was attempted.\n"
                    f"Final address: {page.url}\nPage title: {page.title()}\n"
                    f"Password box still showing after clicking Login: {'YES' if still_login else 'no'}\n"
                    f"Error/alert messages on screen: {' | '.join(alerts) if alerts else 'none'}\n"
                )
                if bills:
                    if still_login:
                        facts += "Bill download: not attempted, because the login did not get past the sign-in form.\n"
                    else:
                        try:
                            facts += _download_bills(page, bills["folder"], bills["pattern"], bills.get("text", "")) + "\n"
                        except Exception as exc:
                            facts += f"Bill download stopped with an error: {type(exc).__name__}: {str(exc)[:200]}\n"
                facts += f"Visible page text after login:\n{body}"
            finally:
                browser.close()
    except Exception as exc:
        log.info("Browser login failed: %s", exc)
        return (f"{head}: the browser login itself failed to run ({type(exc).__name__}: {str(exc)[:200]}). "
                "Login status: not tested. Report exactly this; invent nothing.")
    return facts


def portal_placeholders(portal_id: str) -> dict[str, str]:
    """Values for [URL], [USER ID], [PASSWORD], [NAMING FORMAT] in a task's text. The password is never filled in."""
    from .db import SessionLocal
    from .models import Portal

    with SessionLocal() as db:
        p = db.get(Portal, portal_id)
        if not p:
            return {}
        return {"url": p.url.strip(), "user": p.username, "name": p.name}


def fill_placeholders(text: str, values: dict[str, str]) -> str:
    if not text or not values:
        return text
    reps = [
        (r"\[\s*(?:dashboard |portal |login )?url\s*\]", values["url"]),
        (r"\[\s*(?:user ?id|user ?name|login ?id|login|email)\s*\]", values["user"]),
        (r"\[\s*password\s*\]", "(saved password from Portal credentials, typed in by the app and never shown)"),
        (r"\[\s*naming format\s*\]", DEFAULT_BILL_NAME),
    ]
    for rx, val in reps:
        text = re.sub(rx, lambda _m: val, text, flags=re.I)
    return text


def portal_context(portal_id: str, task_text: str = "") -> str | None:
    """Sign in to a saved portal (Portal credentials) and return the page text behind the login.

    Works for sites that use a normal HTML sign-in form or HTTP Basic auth. It cannot get past
    JavaScript-only logins, captchas or two-step codes; in that case the model is told it failed.
    The password is used only to sign in and is never put in the text sent to the model.
    """
    from .db import SessionLocal
    from .models import Portal
    from .vault import decrypt

    with SessionLocal() as db:
        p = db.get(Portal, portal_id)
        if not p:
            return "A saved portal login was chosen for this task, but it has been deleted."
        name, url, user = p.name, p.url.strip(), p.username
        try:
            password = decrypt(p.password_enc) if p.password_enc else ""
        except Exception:
            return f"Portal '{name}': the saved password could not be read, so no data was fetched."

    head = f"Portal '{name}' ({url}), signed in as {user}"
    if not url:
        return f"Portal '{name}' has no web address saved, so no data was fetched."
    if not _is_public(url):
        return f"Portal '{name}': only public web addresses can be opened, so no data was fetched."

    if wants_bills(task_text):  # downloading needs the real browser, whatever kind of login the site has
        bills = {"folder": bills_folder(name), "pattern": bill_name_pattern(task_text), "text": task_text}
        return _browser_login(head, url, user, password, bills=bills) or (
            f"{head}: downloading bills needs the browser add-on (Playwright), which is not installed. "
            "Nothing was downloaded. Report exactly this."
        )

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    hdr = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,text/plain"}

    def open_(req_url, data=None, extra=None):
        req = urllib.request.Request(req_url, data=data, headers={**hdr, **(extra or {})})
        with opener.open(req, timeout=TIMEOUT_S) as r:
            return r.read(2_000_000).decode(r.headers.get_content_charset() or "utf-8", errors="replace"), r.geturl()

    try:
        try:
            html, final = open_(url)
        except urllib.error.HTTPError as exc:
            if exc.code != 401:
                raise
            import base64
            token = base64.b64encode(f"{user}:{password}".encode()).decode()
            html, final = open_(url, extra={"Authorization": f"Basic {token}"})
        form = _login_form(html)
        if form:
            fields = {}
            filled_user = False
            for i in form["inputs"]:
                if i["type"] == "password":
                    fields[i["name"]] = password
                elif i["type"] in ("text", "email") and not filled_user:
                    fields[i["name"]] = user
                    filled_user = True
                elif i["type"] in ("hidden", "checkbox") or i["value"]:
                    fields[i["name"]] = i["value"]
            action = urllib.parse.urljoin(final, form["action"])
            if not _is_public(action):
                return f"{head}: the sign-in form points somewhere that is not allowed. No data fetched."
            body = urllib.parse.urlencode(fields).encode()
            if form["method"] == "post":
                html, final = open_(action, data=body, extra={"Content-Type": "application/x-www-form-urlencoded"})
            else:
                html, final = open_(action + ("&" if "?" in action else "?") + body.decode())
            if final.rstrip("/") != url.rstrip("/") and not _login_form(html):
                try:
                    html, final = open_(url)  # land on the page that was asked for
                except Exception:
                    pass
            if _login_form(html):
                return (f"{head}: sign-in did not work (wrong password, or the site needs JavaScript, a captcha or a "
                        "verification code). No data was fetched. Tell the user this; do not invent any portal data.")
    except Exception as exc:
        log.info("Portal %s failed: %s", name, exc)
        return f"{head}: could not open the portal ({type(exc).__name__}). No data was fetched. Tell the user this."

    t = _Text()
    t.feed(html)
    text = _squash("".join(t.parts))[:MAX_PAGE_CHARS]
    if not form and (re.search(r"log[_-]?in|sign[_-]?in", final, re.I) or re.search(r"\bpassword\b", text, re.I)):
        browsed = _browser_login(head, url, user, password)
        if browsed:
            return browsed
        return (f"{head}: this is a login page whose sign-in form is built by JavaScript, so a plain page fetch cannot "
                "sign in. NO sign-in was attempted and NO account data was fetched. Report exactly this to the user "
                "(login status: not tested). Do not describe the page as an error, and do not invent results.")
    if len(text) < 50:
        return f"{head}: signed in, but the page has no readable text (it probably needs JavaScript)."
    return f"{head}. Page content after sign-in ({final}):\n{text}"


def portal_augment(prompt: str, portal_id: str, task_text: str = "") -> str:
    try:
        ctx = portal_context(portal_id, task_text or prompt)
    except Exception as exc:
        log.info("portal_context failed: %s", exc)
        ctx = "A portal login was chosen but it could not be used. Tell the user; do not invent data."
    if not ctx:
        return prompt
    return f"=== PORTAL DATA (fetched just now) ===\n{ctx}\n=== END PORTAL DATA ===\n\n{prompt}"


# ---------- entry point ----------

def build_context(prompt: str) -> str:
    """Return extra text to put in front of the model, or '' when there's nothing to add."""
    chunks = []
    for tool in (weather_context, link_context, search_context):
        try:
            got = tool(prompt)
        except Exception as exc:
            log.info("%s failed: %s", tool.__name__, exc)
            continue
        if got:
            chunks.append(got)
            if tool is weather_context:
                break  # an exact answer; skip the noisier tools
    return "\n\n".join(chunks)


def augment(prompt: str) -> str:
    ctx = build_context(prompt)
    if not ctx:
        return prompt
    return (
        "Use the live data below, fetched just now, to answer. Do not say you cannot browse the internet.\n\n"
        f"=== LIVE DATA ===\n{ctx}\n=== END LIVE DATA ===\n\n{prompt}"
    )
