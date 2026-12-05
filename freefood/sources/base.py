"""Shared helpers for source adapters."""
from __future__ import annotations

import html
import logging
import re
import time
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup

log = logging.getLogger("freefood")

USER_AGENT = (
    "KingstonFreeFoodBot/1.0 (+student project; collects public event listings; "
    "contact via the project's GitHub repository)"
)


@dataclass
class SourceReport:
    id: str
    label: str
    ok: bool = True
    fetched: int = 0
    kept: int = 0
    error: str = ""
    skipped: str = ""           # reason the adapter did not run (e.g. missing API key)
    notes: list[str] = field(default_factory=list)


class Http:
    """Polite HTTP client: one session, a timeout, retries, and a delay between requests."""

    def __init__(self, delay: float = 1.0, timeout: float = 20.0):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = USER_AGENT
        self.delay = delay
        self.timeout = timeout
        self._last = 0.0

    def get(self, url: str, **kw) -> requests.Response:
        last_exc: Exception | None = None
        for attempt in range(3):
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                r = self.s.get(url, timeout=self.timeout, **kw)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"{r.status_code} from {url}", response=r)
                r.raise_for_status()
                return r
            except requests.RequestException as e:
                last_exc = e
                status = getattr(getattr(e, "response", None), "status_code", None)
                if status and 400 <= status < 500 and status != 429:
                    break
                time.sleep(2 ** attempt)
        assert last_exc is not None
        raise last_exc


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    if "<" in s:
        s = BeautifulSoup(s, "html.parser").get_text(" ")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()
