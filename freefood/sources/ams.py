"""WordPress "The Events Calendar" REST API (myams.org and many club/venue sites)."""
from __future__ import annotations

from datetime import datetime, timedelta

from ..dates import TZ, parse_structured
from ..models import RawItem
from .base import Http, SourceReport, strip_html


def parse_events(payload: dict, source_id: str) -> list[RawItem]:
    out = []
    for ev in payload.get("events", []):
        venue = ev.get("venue") or {}
        if isinstance(venue, list):
            venue = venue[0] if venue else {}
        organizer = ev.get("organizer") or []
        if isinstance(organizer, dict):
            organizer = [organizer]
        cats = ", ".join(c.get("name", "") for c in ev.get("categories") or [])
        out.append(RawItem(
            source=source_id,
            title=strip_html(ev.get("title")),
            text=" ".join(filter(None, [strip_html(ev.get("description")), cats,
                                         f"Cost: {ev['cost']}" if ev.get("cost") else ""])),
            url=ev.get("url", ""),
            start=parse_structured(ev.get("start_date")),
            end=parse_structured(ev.get("end_date")),
            location=", ".join(filter(None, [venue.get("venue"), venue.get("address")])),
            organizer=", ".join(strip_html(o.get("organizer")) for o in organizer if o.get("organizer")),
            image=(ev.get("image") or {}).get("url", "") if isinstance(ev.get("image"), dict) else "",
            extra={"all_day": bool(ev.get("all_day"))},
        ))
    return out


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    out: list[RawItem] = []
    start = datetime.now(TZ).strftime("%Y-%m-%d")
    end = (datetime.now(TZ) + timedelta(days=cfg.get("days_ahead", 21))).strftime("%Y-%m-%d")
    for base in cfg["urls"]:
        url = f"{base.rstrip('/')}/wp-json/tribe/events/v1/events"
        params = {"start_date": start, "end_date": end, "per_page": 50, "page": 1}
        for _ in range(cfg.get("max_pages", 4)):
            data = http.get(url, params=params).json()
            out += parse_events(data, cfg["id"])
            if params["page"] >= int(data.get("total_pages") or 1):
                break
            params["page"] += 1
    return out
