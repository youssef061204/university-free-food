"""Reddit search via the public JSON endpoints (read-only, low volume)."""
from __future__ import annotations

from datetime import datetime

from ..dates import TZ
from ..models import RawItem
from .base import Http, SourceReport, strip_html


def parse_listing(payload: dict, source_id: str) -> list[RawItem]:
    out = []
    for child in payload.get("data", {}).get("children", []):
        p = child.get("data", {})
        if p.get("removed_by_category") or p.get("over_18"):
            continue
        out.append(RawItem(
            source=source_id,
            title=strip_html(p.get("title")),
            text=strip_html(p.get("selftext")),
            url="https://www.reddit.com" + p.get("permalink", ""),
            posted_at=datetime.fromtimestamp(p.get("created_utc", 0), TZ) if p.get("created_utc") else None,
            organizer=f"r/{p.get('subreddit', '')}",
        ))
    return out


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    out: list[RawItem] = []
    seen = set()
    for sub in cfg["subreddits"]:
        url = f"https://www.reddit.com/r/{sub}/search.json"
        params = {"q": cfg["query"], "restrict_sr": 1, "sort": "new", "t": cfg.get("window", "week"), "limit": 50}
        for item in parse_listing(http.get(url, params=params).json(), cfg["id"]):
            if item.url not in seen:
                seen.add(item.url)
                out.append(item)
    return out
