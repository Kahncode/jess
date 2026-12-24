"""A moment or a day as said: "14:30" today, "tomorrow at 09:00", "Thu 17/12 at 14:30"; "today", "Thu 17/12"."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def said_day(day: date, today: date) -> str:
    if day == today:
        return "today"
    if day == today + timedelta(days=1):
        return "tomorrow"
    return f"{_DAYS[day.weekday()]} {day:%d/%m}"


def said(at: datetime, home: ZoneInfo, now: datetime) -> str:
    local, today = at.astimezone(home), now.astimezone(home).date()
    if local.date() == today:
        return f"{local:%H:%M}"
    return f"{said_day(local.date(), today)} at {local:%H:%M}"
