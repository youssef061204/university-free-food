import json
from datetime import datetime
from pathlib import Path

import yaml

from freefood import pipeline
from freefood.dates import TZ
from freefood.sources import ams, instagram, reddit, rss, webpages

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=TZ)


def test_ams_parser():
    items = ams.parse_events(json.loads((FIX / "ams_events.json").read_text()), "ams")
    assert len(items) == 4
    first = items[0]
    assert first.title == "Engineering Society Exam Kickoff – Free Pizza!"
    assert first.location.startswith("Beamish-Munro Hall")
    assert first.organizer == "EngSoc" and first.start.hour == 12


def test_reddit_parser():
    items = reddit.parse_listing(json.loads((FIX / "reddit.json").read_text()), "reddit")
    assert len(items) == 3 and items[0].url.startswith("https://www.reddit.com/r/queensuniversity/")


def test_rss_parser():
    items = rss.parse_feed((FIX / "queens.rss").read_text(), "queens_calendar")
    assert [i.title for i in items] == ["Grad Club Coffee Break", "Thesis Writing Workshop"]
    assert "Coffee and snacks provided" in items[0].text


def test_instagram_parser():
    items = instagram.parse_business_discovery(json.loads((FIX / "instagram.json").read_text()), "instagram", "queens_csc")
    assert items[0].organizer == "@queens_csc" and items[0].posted_at is not None


def test_webpage_parser_ignores_footer():
    items = webpages.parse_page((FIX / "quic.html").read_text(), "https://quic.queensu.ca/events", "quic")
    assert [i.title for i in items] == ["Community Soup Lunch"]
    assert items[0].url == "https://quic.queensu.ca/community-soup-lunch-12"


class FakeResp:
    def __init__(self, body):
        self.text = body

    def json(self):
        return json.loads(self.text)


class FakeHttp:
    """Routes URLs to fixture files; anything unknown raises like a network error."""

    def get(self, url, **kw):
        if "tribe/events" in url:
            return FakeResp((FIX / "ams_events.json").read_text())
        if "reddit.com" in url:
            return FakeResp((FIX / "reddit.json").read_text())
        if url.endswith("/eventscalendar/calendar/rss"):
            return FakeResp('<!DOCTYPE html><html><head><link rel="alternate" type="application/rss+xml" '
                            'href="/eventscalendar/rss/feed.xml"></head><body>RSS info</body></html>')
        if url.endswith("/rss/feed.xml"):
            return FakeResp((FIX / "queens.rss").read_text())
        if "quic.queensu.ca" in url:
            return FakeResp((FIX / "quic.html").read_text())
        raise ConnectionError(f"offline: {url}")


def test_end_to_end(tmp_path, monkeypatch):
    monkeypatch.delenv("IG_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    out = tmp_path / "events.json"
    doc = pipeline.run(pipeline.ROOT / "config" / "sources.yaml", out, now=NOW, http=FakeHttp())
    assert json.loads(out.read_text()) == doc

    titles = [l["title"] for l in doc["listings"]]
    assert "Engineering Society Exam Kickoff – Free Pizza!" in titles
    assert "Free BBQ outside Stauffer tomorrow at 1pm" in titles
    assert "Grad Club Coffee Break" in titles
    assert "Community Soup Lunch" in titles
    # noise and past events are filtered out
    assert not any("Food Drive" in t or "Chess" in t or "gluten" in t.lower() or "Thesis" in t for t in titles)
    assert "Last Week's Pancake Social" not in titles

    bbq = next(l for l in doc["listings"] if l["title"].startswith("Free BBQ"))
    assert bbq["start"].startswith("2026-12-05T13:00") and bbq["on_campus"]

    wings = next(l for l in doc["listings"] if "Wing night" in l["title"])
    assert wings["kind"] == "deal"

    # hand-checked recurring entries are included and sorted last
    assert doc["listings"][-1]["recurring"]
    assert doc["counts"]["recurring"] == len(yaml.safe_load((pipeline.ROOT / "config/deals.yaml").read_text()))

    status = {s["id"]: s for s in doc["sources"]}
    assert status["instagram"]["skipped"] and status["google"]["skipped"]
    assert not status["queens_calendar_pages"]["ok"]     # offline in the fake -> reported, not fatal
    assert status["ams"]["ok"] and status["ams"]["kept"] == 1
    assert status["queens_calendar"]["ok"] and status["queens_calendar"]["kept"] == 1
    assert any("blocks scanned" in n for n in status["quic"]["notes"])


def test_dedupe_keeps_best():
    a = pipeline.Listing(id="1", kind="free_food", title="Free Pizza Study Break", summary="", url="a",
                         source="reddit", source_label="Reddit", start="2026-12-08T17:00:00-05:00", end=None,
                         all_day=False, location="", on_campus=True, organizer="", foods=[], score=3, reasons=[])
    b = pipeline.Listing(**{**a.to_dict(), "id": "2", "title": "Study Break: free pizza!", "source": "ams",
                            "source_label": "AMS", "score": 5, "reasons": []})
    out = pipeline.dedupe([a, b])
    assert len(out) == 1 and out[0].source == "ams" and "also on Reddit" in out[0].reasons


def test_rss_discovers_feed_from_web_page():
    html = '<html><head></head><body><a href="/eventscalendar/rss/weekly/all">RSS</a></body></html>'
    assert rss.discover_feeds(html, "https://www.queensu.ca/eventscalendar/calendar/rss") == [
        "https://www.queensu.ca/eventscalendar/rss/weekly/all"]


def test_reddit_403_explains_fix(monkeypatch):
    import pytest
    import requests

    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)

    class Blocked:
        def get(self, url, **kw):
            raise requests.HTTPError("403 Client Error: Blocked")

    rep = pipeline.SourceReport(id="reddit", label="Reddit")
    with pytest.raises(RuntimeError, match="REDDIT_CLIENT_ID"):
        reddit.collect({"id": "reddit", "subreddits": ["x"], "query": "free"}, Blocked(), rep)
