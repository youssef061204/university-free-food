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
        key = f"{l.campus_id}|{key}"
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


def _raw_to_json(it: RawItem) -> dict:
    d = dict(it.__dict__)
    for k in ("start", "end", "posted_at"):
        d[k] = d[k].isoformat() if d[k] else None
    return d


def _raw_from_json(d: dict) -> RawItem:
    d = dict(d)
    for k in ("start", "end", "posted_at"):
        d[k] = datetime.fromisoformat(d[k]) if d.get(k) else None
    return RawItem(**d)


def collect_source(src: dict, http: Http, rep: SourceReport, now: datetime, cache_dir: Path) -> list[RawItem]:
    """Run an adapter, or reuse its cached results if it ran recently (``every_hours``)."""
    every = src.get("every_hours")
    cache = cache_dir / f"{src['id']}.json"
    if every and cache.exists():
        saved = json.loads(cache.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(saved["fetched_at"])
        # Small grace so a 12h schedule isn't skipped by a run that starts a few minutes early.
        if now - fetched_at < timedelta(hours=every) - timedelta(minutes=30):
            rep.notes.append(f"checked {fetched_at:%b %d %H:%M}; next check after {every}h")
            return [_raw_from_json(d) for d in saved["items"]]
    raw = ADAPTERS[src["type"]](src, http, rep)
    if every and not rep.skipped and rep.ok:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"fetched_at": now.isoformat(), "items": [_raw_to_json(i) for i in raw]},
                                    ensure_ascii=False), encoding="utf-8")
    return raw


def run(config_path: Path, out_path: Path, now: datetime | None = None,
        http: Http | None = None, only: set[str] | None = None, cache_dir: Path | None = None) -> dict:
    now = now or datetime.now(TZ)
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    http = http or Http(delay=cfg.get("request_delay_seconds", 1.0), host_delays=cfg.get("crawl_delays"))
    cache_dir = cache_dir or ROOT / "data" / "cache"
    listings: list[Listing] = []
    reports: list[SourceReport] = []
    previous = []
    if out_path.exists() and not only:
        try:
            previous = json.loads(out_path.read_text(encoding="utf-8")).get("listings", [])
        except (OSError, ValueError):
            pass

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
            raw = collect_source(src, http, rep, now, cache_dir)
        except Exception as e:
            rep.ok, rep.error = False, f"{type(e).__name__}: {str(e)[:300]}"
            log.warning("source %s failed: %s", src["id"], rep.error)
            for saved in previous:
                if saved.get("source") != src["id"] or not saved.get("start"):
                    continue
                try:
                    last = datetime.fromisoformat(saved.get("end") or saved["start"])
                    if last >= now:
                        listings.append(Listing(**saved))
                except (ValueError, TypeError):
                    continue
            continue
        rep.fetched = len(raw)
        for item in raw:
            l = to_listing(item, src["label"], now)
            if l:
                l.campus_id = item.extra.get("campus", src.get("campus", "queens"))
                l.verified = item.extra.get("verified", "")
                l.category = item.extra.get("category", "event" if not l.recurring else "deal")
                l.discount = item.extra.get("discount", "")
                blob = f"{item.title} {item.text}"
                conditional = re.search(r"\b(?:with (?:a |any )?purchase|buy one|bogo|minimum spend|paid admission)\b", blob, re.I)
                if conditional and l.kind == "free_food":
                    l.kind = "deal"
                l.price_cents = item.extra.get("price_cents", 0 if l.kind == "free_food" else None)
                if l.kind == "deal" and l.price_cents is None:
                    explicit = re.search(r"\$\s*(\d+(?:\.\d{1,2})?)\s+(?:pizza|meal|lunch|dinner|burger|sandwich|wings|coffee|breakfast)\b", blob, re.I)
                    if explicit and not conditional:
                        l.price_cents = round(float(explicit.group(1)) * 100)
                if not l.category or l.category == "deal":
                    if re.search(r"food bank|food support|food security", l.title, re.I):
                        l.category = "support"
                l.dietary = [d for d in ("vegetarian", "vegan", "halal", "kosher", "gluten-free") if re.search(rf"\b{d}\s+(?:options?|meals?|food|available)\b", blob, re.I)]
                if l.campus_id == "queens" and "Robert Sutherland Hall" in l.location:
                    l.lat, l.lng = 44.22733, -76.49735
                l.lat, l.lng = item.extra.get("lat", l.lat), item.extra.get("lng", l.lng)
                if l.campus_id == "waterloo" and "SLC Great Hall" in l.location:
                    l.lat, l.lng, l.on_campus = 43.47202, -80.54507, True
                if l.campus_id == "ottawa" and "Tabaret Hall" in blob:
                    l.location, l.lat, l.lng, l.on_campus = "Tabaret Hall", 45.42453, -75.68641, True
                if not l.recurring:
                    l.verified = now.date().isoformat()
                l.eligibility = item.extra.get("eligibility", "")
                if l.campus_id != "queens":
                    l.on_campus = bool(src.get("on_campus", False))
                if l.campus_id != "queens":
                    l.id = make_id(l.campus_id, l.id)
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
    temp = out_path.with_suffix(".tmp")
    temp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    temp.replace(out_path)
    return doc
