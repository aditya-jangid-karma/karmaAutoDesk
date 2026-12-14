"""When does an automation run next? Times are the server's local time."""
import calendar
from datetime import datetime, timedelta, timezone

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _local(utc_naive: datetime) -> datetime:
    return utc_naive.replace(tzinfo=timezone.utc).astimezone()


def compute_next(frequency: str, hhmm: str, weekday, month_day, after_utc: datetime) -> datetime:
    """The first run time strictly after `after_utc`, as naive UTC."""
    hh, mm = int(hhmm[:2]), int(hhmm[3:5])
    now = _local(after_utc)
    at = lambda d: d.replace(hour=hh, minute=mm, second=0, microsecond=0)  # noqa: E731

    if frequency == "daily":
        cand = at(now)
        if cand <= now:
            cand = at(now + timedelta(days=1))
    elif frequency == "weekly":
        wd = 0 if weekday is None else weekday
        cand = at(now + timedelta(days=(wd - now.weekday()) % 7))
        if cand <= now:
            cand = at(cand + timedelta(days=7))
    else:  # monthly
        md = month_day or 1
        year, month = now.year, now.month
        while True:
            day = min(md, calendar.monthrange(year, month)[1])
            cand = at(now.replace(year=year, month=month, day=day))
            if cand > now:
                break
            month += 1
            if month > 12:
                year, month = year + 1, 1
    return cand.astimezone(timezone.utc).replace(tzinfo=None)


def label(frequency: str, hhmm: str, weekday, month_day) -> str:
    if frequency == "weekly":
        return f"Weekly on {DAYS[weekday or 0]} at {hhmm}"
    if frequency == "monthly":
        return f"Monthly on day {month_day or 1} at {hhmm}"
    return f"Daily at {hhmm}"
