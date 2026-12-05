"""Reddit search.

Reddit blocks anonymous requests from cloud servers such as GitHub Actions. With
REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET set (a free "script" app at
reddit.com/prefs/apps), this uses the official OAuth API. Without them it falls
back to the public JSON endpoint, which works from home connections.
"""
from __future__ import annotations

import os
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


def _oauth_token(http: Http) -> str | None:
    cid, secret = os.getenv("REDDIT_CLIENT_ID"), os.getenv("REDDIT_CLIENT_SECRET")
    if not (cid and secret):
        return None
    r = http.s.post("https://www.reddit.com/api/v1/access_token", auth=(cid, secret),
                    data={"grant_type": "client_credentials"}, timeout=http.timeout)
    r.raise_for_status()
    return r.json()["access_token"]


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    token = _oauth_token(http)
    base = "https://oauth.reddit.com" if token else "https://www.reddit.com"
    headers = {"Authorization": f"bearer {token}"} if token else {}
    out: list[RawItem] = []
    seen = set()
    for sub in cfg["subreddits"]:
        url = f"{base}/r/{sub}/search" + ("" if token else ".json")
        params = {"q": cfg["query"], "restrict_sr": 1, "sort": "new", "t": cfg.get("window", "week"),
                  "limit": 50, "raw_json": 1}
        try:
            data = http.get(url, params=params, headers=headers).json()
        except Exception as e:
            if not token and "403" in str(e):
                raise RuntimeError("Reddit blocks anonymous requests from this server; "
                                   "set REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET") from None
            raise
        for item in parse_listing(data, cfg["id"]):
            if item.url not in seen:
                seen.add(item.url)
                out.append(item)
    return out
