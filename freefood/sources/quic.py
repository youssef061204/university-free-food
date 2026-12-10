"""QUIC (Queen's University International Centre) upcoming events.

The listing page only has date, time, title and location, so the adapter also
reads each event's own page for the description. Repeating events (e.g. daily
drop-in advising) are fetched once per title.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..dates import MONTHS, TZ
from ..models import RawItem
from .base import Http, SourceReport, strip_html

TIME_RANGE = re.compile(r"(\d{1,2}):(\d{2})\s*([ap])\.?m\.?(?:\s*[-–]\s*(\d{1,2}):(\d{2})\s*([ap])\.?m\.?)?", re.I)


def _t(h: str, m: str, ap: str) -> time:
    hour = int(h) % 12 + (12 if ap.lower() == "p" else 0)
    return time(hour, int(m))


def _day(month_txt: str, day_txt: str, today: date) -> date | None:
    try:
        month, day = MONTHS[month_txt.strip()[:3].lower()], int(day_txt)
    except (KeyError, ValueError):
        return None
    for year in (today.year, today.year + 1):
        d = date(year, month, day)
        if (d - today).days >= -31:
            return d
    return None


def parse_listing(html_text: str, base_url: str, source_id: str, today: date) -> list[RawItem]:
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for card in soup.select(".event-card"):
        title_a = card.select_one(".card-title a") or card.find("a", href=True)
        if not title_a:
            continue
        month, day = card.select_one(".month"), card.select_one(".date")
        d = _day(month.get_text(), day.get_text(), today) if month and day else None
        start = end = None
        all_day = True
        tm = card.select_one(".time")
        if d and tm and (m := TIME_RANGE.search(tm.get_text(" "))):
            start = datetime.combine(d, _t(m[1], m[2], m[3]), TZ)
            if m[4]:
                end = datetime.combine(d, _t(m[4], m[5], m[6]), TZ)
            all_day = False
        elif d:
            start = datetime.combine(d, time(0, 0), TZ)
        loc = card.select_one(".location")
        out.append(RawItem(
            source=source_id, title=strip_html(title_a.get_text()), url=urljoin(base_url, title_a["href"]),
            start=start, end=end, location=strip_html(loc.get_text()) if loc else "",
            extra={"all_day": all_day},
        ))
    return out


def parse_detail(html_text: str) -> str:
    soup = BeautifulSoup(html_text, "html.parser")
    art = soup.find("article") or soup.find(id="main-content")
    if not art:
        return ""
    for bad in art(["script", "style", "nav", "form"]):
        bad.decompose()
    # Prefer the description paragraphs; the labels ("Date", "Location") are short <p>s too.
    paras = [strip_html(p.get_text(" ")) for p in art.find_all("p")]
    body = " ".join(t for t in paras if len(t) > 25)
    return body or strip_html(art.get_text(" "))


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    url = cfg["urls"][0]
    items = parse_listing(http.get(url).text, url, cfg["id"], datetime.now(TZ).date())
    details: dict[str, str] = {}
    for it in items:
        if it.title in details or len(details) >= cfg.get("max_detail_pages", 12):
            continue
        try:
            details[it.title] = parse_detail(http.get(it.url).text)
        except Exception as e:
            details[it.title] = ""
            report.notes.append(f"{it.url}: {e}")
    for it in items:
        it.text = details.get(it.title, "")
        if not it.location:
            it.location = cfg.get("location", "")
    report.notes.append(f"{len(items)} events listed, {len(details)} event pages read")
    return items
