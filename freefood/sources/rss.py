"""Generic RSS 2.0 / Atom adapter (used for the Queen's Events Calendar feed)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from ..dates import parse_structured
from ..models import RawItem
from .base import Http, SourceReport, strip_html

ATOM = "{http://www.w3.org/2005/Atom}"


def _t(el, *names):
    for n in names:
        found = el.find(n)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


def parse_feed(xml_text: str, source_id: str) -> list[RawItem]:
    root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    items: list[RawItem] = []
    for it in root.iter("item"):
        link = _t(it, "link", "guid")
        desc = _t(it, "description", "{http://purl.org/rss/1.0/modules/content/}encoded")
        items.append(RawItem(
            source=source_id,
            title=strip_html(_t(it, "title")),
            text=strip_html(desc),
            url=link,
            posted_at=parse_structured(_t(it, "pubDate", "{http://purl.org/dc/elements/1.1/}date")),
            # Some event feeds (incl. Drupal calendars) put the event time in these:
            start=parse_structured(_t(it, "{http://purl.org/rss/1.0/modules/event/}startdate",
                                      "startDate", "start_date")),
            location=strip_html(_t(it, "{http://purl.org/rss/1.0/modules/event/}location", "location")),
        ))
    for e in root.iter(f"{ATOM}entry"):
        link_el = e.find(f"{ATOM}link")
        items.append(RawItem(
            source=source_id,
            title=strip_html(_t(e, f"{ATOM}title")),
            text=strip_html(_t(e, f"{ATOM}content", f"{ATOM}summary")),
            url=link_el.get("href", "") if link_el is not None else "",
            posted_at=parse_structured(_t(e, f"{ATOM}published", f"{ATOM}updated")),
        ))
    return items


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    out: list[RawItem] = []
    errors = []
    for url in cfg["urls"]:
        try:
            out += parse_feed(http.get(url).text, cfg["id"])
        except Exception as e:  # one bad feed shouldn't sink the others
            errors.append(f"{url}: {e}")
    if errors and not out:
        raise RuntimeError("; ".join(errors))
    report.notes += errors
    return out
