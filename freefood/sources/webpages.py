"""Generic web page adapter: finds event-like blocks on listing pages.

Used for pages with no feed (QUIC events, Queen's daily calendar pages, a
restaurant's specials page). It splits the page into blocks (articles, list
items, cards) and keeps blocks that mention food; the classifier decides the rest.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..classify import FOOD_RE
from ..dates import TZ
from ..models import RawItem
from .base import Http, SourceReport, strip_html

BLOCK_SELECTORS = [
    "article", ".views-row", ".event", ".event-item", ".tribe-events-calendar-list__event",
    ".card", "li.event", ".post", ".entry", ".special", ".menu-item",
]


def parse_page(html_text: str, base_url: str, source_id: str, location: str = "",
               stats: dict | None = None) -> list[RawItem]:
    soup = BeautifulSoup(html_text, "html.parser")
    for bad in soup(["script", "style", "nav", "footer", "header", "form"]):
        bad.decompose()
    blocks = []
    for sel in BLOCK_SELECTORS:
        blocks = soup.select(sel)
        if len(blocks) >= 1:
            break
    if not blocks:
        blocks = [h.parent for h in soup.find_all(["h2", "h3"]) if h.parent]
    if stats is not None:
        stats["blocks"] = stats.get("blocks", 0) + len(blocks)
    out, seen = [], set()
    for b in blocks:
        text = strip_html(b.get_text(" "))
        if not text or not FOOD_RE.search(text) or text in seen:
            continue
        seen.add(text)
        heading = b.find(["h1", "h2", "h3", "h4", "a"])
        title = strip_html(heading.get_text(" ")) if heading else text[:100]
        a = b.find("a", href=True)
        url = urljoin(base_url, a["href"]) if a else base_url
        out.append(RawItem(source=source_id, title=title[:160], text=text[:2000], url=url, location=location))
    return out


def expand_urls(cfg: dict) -> list[str]:
    """Supports {date} templates, e.g. the Queen's daily calendar pages."""
    urls = []
    today = datetime.now(TZ).date()
    for u in cfg["urls"]:
        if "{date}" in u:
            for d in range(cfg.get("days_ahead", 7)):
                urls.append(u.format(date=(today + timedelta(days=d)).strftime("%Y%m%d")))
        else:
            urls.append(u)
    return urls


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    out: list[RawItem] = []
    errors = []
    stats: dict = {}
    urls = expand_urls(cfg)
    for url in urls:
        try:
            out += parse_page(http.get(url).text, url, cfg["id"], cfg.get("location", ""), stats)
        except Exception as e:
            errors.append(f"{url}: {e}")
    report.notes.append(f"{len(urls) - len(errors)} page(s), {stats.get('blocks', 0)} blocks scanned, "
                        f"{len(out)} mention food")
    if errors and not out:
        raise RuntimeError("; ".join(errors[:3]))
    report.notes += errors[:5]
    return out
