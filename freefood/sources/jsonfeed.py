"""JSON Feed adapter, used for the Queen's Events Calendar's official feed
(https://www.queensu.ca/eventscalendar/feed/json/<timespan>/all).

Queen's adds event details under ``_qvents``. Contact names, emails and phone
numbers are left out on purpose: they are personal data and the site doesn't need them.
"""
from __future__ import annotations

from ..dates import parse_structured
from ..models import RawItem
from .base import Http, SourceReport, strip_html


def parse_feed(payload: dict, source_id: str) -> list[RawItem]:
    out = []
    for it in payload.get("items", []):
        q = it.get("_qvents") or {}
        text = strip_html(it.get("content_text") or it.get("content_html") or it.get("summary"))
        if q.get("cost"):
            text = f"{text} Cost: {strip_html(q['cost'])}"
        out.append(RawItem(
            source=source_id,
            title=strip_html(it.get("title")),
            text=text,
            url=it.get("url", ""),
            start=parse_structured(q.get("start_datetime") or it.get("date_published")),
            end=parse_structured(q.get("end_datetime")),
            location=strip_html(q.get("location")),
            image=it.get("image", "") or "",
            extra={"all_day": bool(q.get("all_day")), "tags": it.get("tags") or []},
        ))
    return out


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    out: list[RawItem] = []
    for url in cfg["urls"]:
        out += parse_feed(http.get(url).json(), cfg["id"])
    return out
