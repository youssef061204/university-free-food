"""Collect -> classify -> date -> dedupe -> publish JSON."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from .classify import classify, looks_on_campus
from .dates import TZ, extract_when
from .models import Listing, RawItem, make_id
from .sources import ADAPTERS
from .sources.base import Http, SourceReport  # noqa: F401 (re-exported for tests)

log = logging.getLogger("freefood")
ROOT = Path(__file__).resolve().parent.parent

# Posts without a detectable date are still useful if fresh ("free pizza in the JDUC rn").
UNDATED_MAX_AGE = timedelta(days=4)
HORIZON = timedelta(days=30)


def to_listing(item: RawItem, label: str, now: datetime) -> Listing | None:
    if item.extra.get("recurring"):
        # Hand-checked standing deal: trust its declared kind.
        kind = item.extra.get("kind", "deal")
        v = classify(item.title, item.text)
        return Listing(
            id=make_id(item.source, item.title), kind=kind, title=item.title,
            summary=item.text[:400], url=item.url, source=item.source, source_label=label,
            start=None, end=None, all_day=True, location=item.location,
            on_campus=looks_on_campus(item.location), organizer=item.organizer,
            foods=v.foods, score=10.0, reasons=[f"hand-checked {item.extra.get('verified', '')}".strip()],
            recurring=item.extra["recurring"],
        )

    v = classify(item.title, item.text)
    if v.kind is None:
        return None

    start, end, all_day = item.start, item.end, bool(item.extra.get("all_day"))
    if start is None:
        start, all_day = extract_when(f"{item.title}. {item.text}", item.posted_at or now)

    if start is not None:
        last = end or (start + (timedelta(days=1) if all_day else timedelta(hours=3)))
        if last < now or start > now + HORIZON:
            return None
    else:
        if item.posted_at is None or now - item.posted_at > UNDATED_MAX_AGE:
            return None

    summary = item.text
    if summary.lower().startswith(item.title.lower()):
        summary = summary[len(item.title):].lstrip(" .:-")
    return Listing(
        id=make_id(item.title, start.date().isoformat() if start else item.url),
        kind=v.kind, title=item.title, summary=summary[:400].rstrip() + ("…" if len(summary) > 400 else ""),
        url=item.url, source=item.source, source_label=label,
        start=start.isoformat() if start else None, end=end.isoformat() if end else None,
        all_day=all_day, location=item.location,
        on_campus=looks_on_campus(item.location, item.title, item.text, item.organizer),
        organizer=item.organizer, foods=v.foods, score=v.score, reasons=v.reasons,
        image=item.image, posted_at=item.posted_at.isoformat() if item.posted_at else None,
    )


def _title_key(t: str) -> str:
    return " ".join(sorted(set(re.findall(r"[a-z0-9]{3,}", t.lower()))))


def dedupe(listings: list[Listing]) -> list[Listing]:
    """Same event posted on several sources: keep the highest-scoring copy."""
    best: dict[str, Listing] = {}
    for l in listings:
        if l.recurring:
            key = l.id
        elif l.start:
            key = f"{_title_key(l.title)}|{l.start[:10]}"
        else:
            key = l.url or l.id
        cur = best.get(key)
        if cur is None or (l.score, bool(l.start)) > (cur.score, bool(cur.start)):
            if cur is not None:
                l.reasons = list(dict.fromkeys(l.reasons + [f"also on {cur.source_label}"]))
            best[key] = l
    return list(best.values())


def sort_key(l: Listing):
    # Dated items by time, then undated fresh posts, then standing deals.
    if l.recurring:
        return (2, l.title)
    if l.start:
        return (0, l.start)
    return (1, l.posted_at or "")


def run(config_path: Path, out_path: Path, now: datetime | None = None,
        http: Http | None = None, only: set[str] | None = None) -> dict:
    now = now or datetime.now(TZ)
    cfg = yaml.safe_load(config_path.read_text())
    http = http or Http(delay=cfg.get("request_delay_seconds", 1.0))
    listings: list[Listing] = []
    reports: list[SourceReport] = []

    for src in cfg["sources"]:
        if only and src["id"] not in only:
            continue
        if src.get("enabled") is False:
            continue
        rep = SourceReport(id=src["id"], label=src["label"])
        reports.append(rep)
        if "file" in src and not Path(src["file"]).is_absolute():
            src = {**src, "file": str(config_path.parent.parent / src["file"])}
        try:
            raw = ADAPTERS[src["type"]](src, http, rep)
        except Exception as e:
            rep.ok, rep.error = False, f"{type(e).__name__}: {str(e)[:300]}"
            log.warning("source %s failed: %s", src["id"], rep.error)
            continue
        rep.fetched = len(raw)
        for item in raw:
            l = to_listing(item, src["label"], now)
            if l:
                listings.append(l)
                rep.kept += 1
        log.info("%-18s fetched=%-4d kept=%d %s", src["id"], rep.fetched, rep.kept, rep.skipped)

    final = sorted(dedupe(listings), key=sort_key)
    doc = {
        "generated_at": now.isoformat(),
        "timezone": "America/Toronto",
        "counts": {
            "free_food": sum(1 for l in final if l.kind == "free_food" and not l.recurring),
            "deal": sum(1 for l in final if l.kind == "deal" and not l.recurring),
            "recurring": sum(1 for l in final if l.recurring),
        },
        "sources": [r.__dict__ for r in reports],
        "listings": [l.to_dict() for l in final],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    return doc
