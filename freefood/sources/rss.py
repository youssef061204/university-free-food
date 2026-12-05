"""Generic RSS 2.0 / Atom adapter (used for the Queen's Events Calendar feed)."""
from __future__ import annotations

import re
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


def discover_feeds(html_text: str, base_url: str) -> list[str]:
    """If a URL turned out to be a web page, find the RSS/Atom feeds it links to."""
    from urllib.parse import urljoin

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_text, "html.parser")
    found = [l.get("href") for l in soup.find_all("link", rel="alternate")
             if "rss" in (l.get("type") or "") or "atom" in (l.get("type") or "")]
    found += [a["href"] for a in soup.find_all("a", href=True)
              if re.search(r"(?:/rss|\.rss|/feed)(?:[/?]|$)", a["href"], re.I)]
    return list(dict.fromkeys(urljoin(base_url, f) for f in found if f))[:5]


def _looks_like_html(text: str) -> bool:
    head = text.lstrip()[:200].lower()
    return head.startswith("<!doctype html") or head.startswith("<html") or "<head" in head


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    out: list[RawItem] = []
    errors = []
    queue = list(cfg["urls"])
    tried: set[str] = set()
    while queue:
        url = queue.pop(0)
        if url in tried:
            continue
        tried.add(url)
        try:
            body = http.get(url).text
            if _looks_like_html(body):
                feeds = [f for f in discover_feeds(body, url) if f not in tried]
                if not feeds:
                    raise ValueError("got a web page, not a feed, and it links to no feed")
                report.notes.append(f"{url} is a web page; using feeds {feeds}")
                queue += feeds
                continue
            out += parse_feed(body, cfg["id"])
        except Exception as e:  # one bad feed shouldn't sink the others
            errors.append(f"{url}: {e}")
    if errors and not out:
        raise RuntimeError("; ".join(errors))
    report.notes += errors
    return out
