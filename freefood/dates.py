"""Pull an event start time out of free text such as an Instagram caption."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from dateutil import parser as dparser

TZ = ZoneInfo("America/Toronto")

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

MONTH_DAY = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
DAY_MONTH = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\b", re.I)
NUMERIC = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
WEEKDAY = re.compile(r"\b(?:(this|next)\s+)?(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?\b", re.I)
RELATIVE = re.compile(r"\b(today|tonight|tomorrow|tmrw|tmr)\b", re.I)
TIME = re.compile(
    r"\b(?:at\s+|from\s+|@\s*)?(\d{1,2})(?::(\d{2}))?\s*(?:-|–|to)?\s*(?:\d{1,2}(?::\d{2})?\s*)?(a\.?m\.?|p\.?m\.?)\b"
    r"|\b(noon|midday)\b",
    re.I,
)


def to_local(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def parse_structured(value: str | None) -> datetime | None:
    """Parse a date string from an API/feed field."""
    if not value:
        return None
    try:
        return to_local(dparser.parse(value))
    except (ValueError, OverflowError):
        return None


def _time_from(text: str) -> time | None:
    m = TIME.search(text)
    if not m:
        return None
    if m.group(4):
        return time(12, 0)
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = m.group(3).lower().replace(".", "")
    if hour > 12 or minute > 59:
        return None
    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    return time(hour, minute)


def _nearest_year(month: int, day: int, ref: date) -> date | None:
    for year in (ref.year, ref.year + 1, ref.year - 1):
        try:
            d = date(year, month, day)
        except ValueError:
            return None
        # Announcements talk about the near future; allow a bit of the past.
        if -45 <= (d - ref).days <= 300:
            return d
    return None


def extract_when(text: str, ref: datetime) -> tuple[datetime | None, bool]:
    """Return (start, all_day) found in text, interpreting it relative to ``ref``.

    ``ref`` should be when the post was published (falls back to now).
    """
    ref = to_local(ref) or datetime.now(TZ)
    ref_d = ref.date()
    day: date | None = None

    if m := NUMERIC.search(text):
        try:
            day = date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            day = None
    if day is None and (m := MONTH_DAY.search(text)):
        day = _nearest_year(MONTHS[m[1][:3].lower()], int(m[2]), ref_d)
    if day is None and (m := DAY_MONTH.search(text)):
        day = _nearest_year(MONTHS[m[2][:3].lower()], int(m[1]), ref_d)
    if day is None and (m := RELATIVE.search(text)):
        word = m[1].lower()
        day = ref_d + timedelta(days=0 if word in ("today", "tonight") else 1)
    if day is None and (m := WEEKDAY.search(text)):
        prefix = (m[1] or "").lower()
        abbrev = m[2].lower()[:3]
        target = next(i for i, w in enumerate(WEEKDAYS) if w.startswith(abbrev))
        delta = (target - ref_d.weekday()) % 7
        if prefix == "next" and delta == 0:
            delta = 7
        day = ref_d + timedelta(days=delta)

    if day is None:
        return None, False
    t = _time_from(text)
    if t is None:
        return datetime.combine(day, time(0, 0), TZ), True
    return datetime.combine(day, t, TZ), False
