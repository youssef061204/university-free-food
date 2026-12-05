"""Google Programmable Search (Custom Search JSON API).

Set GOOGLE_API_KEY and GOOGLE_CSE_ID. Scraping google.com results pages directly
is against Google's terms and gets blocked quickly, so this uses the official API
(100 free queries/day).
"""
from __future__ import annotations

import os

from ..models import RawItem
from .base import Http, SourceReport, strip_html

API = "https://www.googleapis.com/customsearch/v1"


def parse_results(payload: dict, source_id: str) -> list[RawItem]:
    out = []
    for r in payload.get("items", []):
        meta = ((r.get("pagemap") or {}).get("metatags") or [{}])[0]
        out.append(RawItem(
            source=source_id,
            title=strip_html(r.get("title")),
            text=strip_html(" ".join(filter(None, [r.get("snippet"), meta.get("og:description")]))),
            url=r.get("link", ""),
            organizer=r.get("displayLink", ""),
        ))
    return out


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    key, cx = os.getenv("GOOGLE_API_KEY"), os.getenv("GOOGLE_CSE_ID")
    if not (key and cx):
        report.skipped = "GOOGLE_API_KEY / GOOGLE_CSE_ID not set"
        return []
    out: list[RawItem] = []
    for q in cfg["queries"]:
        data = http.get(API, params={"key": key, "cx": cx, "q": q, "dateRestrict": cfg.get("date_restrict", "w1"),
                                     "num": 10}).json()
        out += parse_results(data, cfg["id"])
    return out
