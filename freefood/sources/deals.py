"""Hand-checked recurring deals from config/deals.yaml."""
from __future__ import annotations

from ..models import RawItem
from .base import Http, SourceReport


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    import yaml
    with open(cfg["file"], encoding="utf-8") as f:
        entries = yaml.safe_load(f) or []
    return [RawItem(
        source=cfg["id"],
        title=e["title"],
        text=e.get("details", ""),
        url=e.get("url", ""),
        location=e.get("location", ""),
        organizer=e.get("business", ""),
        extra={"recurring": e.get("when", ""), "kind": e.get("kind", "deal"),
               "verified": e.get("verified", ""), **{k: e[k] for k in ("campus", "price_cents", "discount", "category", "lat", "lng", "eligibility") if k in e}},
    ) for e in entries]
