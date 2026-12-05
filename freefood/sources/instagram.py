"""Instagram club accounts via the official Instagram Graph API (Business Discovery).

Needs an Instagram professional (business/creator) account linked to a Facebook
Page, plus a long-lived token. Set IG_USER_ID and IG_ACCESS_TOKEN.
Business Discovery can only read public posts from other *professional* accounts;
most club accounts are, and personal ones will be reported as skipped.
"""
from __future__ import annotations

import os

from ..dates import parse_structured
from ..models import RawItem
from .base import Http, SourceReport

GRAPH = "https://graph.facebook.com/{ver}/{ig_user_id}"


def parse_business_discovery(payload: dict, source_id: str, handle: str) -> list[RawItem]:
    bd = payload.get("business_discovery") or {}
    out = []
    for m in (bd.get("media") or {}).get("data", []):
        caption = m.get("caption") or ""
        first_line = caption.strip().split("\n", 1)[0][:120] or f"Post by @{handle}"
        out.append(RawItem(
            source=source_id,
            title=first_line,
            text=caption,
            url=m.get("permalink", f"https://www.instagram.com/{handle}/"),
            posted_at=parse_structured(m.get("timestamp")),
            organizer=f"@{handle}",
            image=m.get("media_url", "") if m.get("media_type") != "VIDEO" else "",
        ))
    return out


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    token, ig_user = os.getenv("IG_ACCESS_TOKEN"), os.getenv("IG_USER_ID")
    if not (token and ig_user):
        report.skipped = "IG_ACCESS_TOKEN / IG_USER_ID not set"
        return []
    handles = [h.lstrip("@") for h in cfg.get("handles", [])]
    if not handles:
        report.skipped = "no Instagram handles listed in config/sources.yaml"
        return []
    out: list[RawItem] = []
    url = GRAPH.format(ver=cfg.get("api_version", "v21.0"), ig_user_id=ig_user)
    fields = ("business_discovery.username({h}){{username,media.limit(%d){{caption,permalink,"
              "timestamp,media_type,media_url}}}}" % cfg.get("posts_per_account", 12))
    for h in handles:
        try:
            data = http.get(url, params={"fields": fields.format(h=h), "access_token": token}).json()
            out += parse_business_discovery(data, cfg["id"], h)
        except Exception as e:
            # Personal accounts and typos land here; don't leak the token in the error text.
            report.notes.append(f"@{h}: {str(e).split('?')[0]}")
    return out
