"""Core data model shared by every source adapter."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime


@dataclass
class RawItem:
    """Something a source found, before classification."""

    source: str                      # adapter id, e.g. "ams", "reddit"
    title: str
    text: str = ""                   # description / caption / body
    url: str = ""
    start: datetime | None = None    # structured start time, if the source has one
    end: datetime | None = None
    location: str = ""
    posted_at: datetime | None = None
    organizer: str = ""
    image: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Listing:
    """A classified item that is published on the site."""

    id: str
    kind: str                        # "free_food" | "deal"
    title: str
    summary: str
    url: str
    source: str
    source_label: str
    start: str | None                # ISO 8601, local time (America/Toronto)
    end: str | None
    all_day: bool
    location: str
    on_campus: bool
    organizer: str
    foods: list[str]
    score: float
    reasons: list[str]
    recurring: str = ""              # e.g. "Every Wednesday" for standing deals
    image: str = ""
    posted_at: str | None = None
    campus_id: str = "queens"
    price_cents: int | None = None
    discount: str = ""
    category: str = ""
    verified: str = ""
    lat: float | None = None
    lng: float | None = None
    eligibility: str = ""
    dietary: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def make_id(*parts: str) -> str:
    norm = "|".join(re.sub(r"\W+", " ", p or "").strip().lower() for p in parts)
    return hashlib.sha1(norm.encode()).hexdigest()[:12]
