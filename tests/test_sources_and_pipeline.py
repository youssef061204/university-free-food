import json
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from freefood import pipeline
from freefood.dates import TZ
from freefood.sources import ams, instagram, jsonfeed, quic, reddit, rss, webpages

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 5, 10, 0, tzinfo=TZ)


def test_ams_parser():
    items = ams.parse_events(json.loads((FIX / "ams_events.json").read_text(encoding="utf-8")), "ams")
    assert len(items) == 4
    first = items[0]
    assert first.title == "Engineering Society Exam Kickoff – Free Pizza!"
    assert first.location.startswith("Beamish-Munro Hall")
    assert first.organizer == "EngSoc" and first.start.hour == 12


def test_reddit_parser():
    items = reddit.parse_listing(json.loads((FIX / "reddit.json").read_text(encoding="utf-8")), "reddit")
    assert len(items) == 3 and items[0].url.startswith("https://www.reddit.com/r/queensuniversity/")


def test_rss_parser():
    items = rss.parse_feed((FIX / "queens.rss").read_text(encoding="utf-8"), "queens_calendar")
    assert [i.title for i in items] == ["Grad Club Coffee Break", "Thesis Writing Workshop"]
    assert "Coffee and snacks provided" in items[0].text


def test_instagram_parser():
    items = instagram.parse_business_discovery(json.loads((FIX / "instagram.json").read_text(encoding="utf-8")), "instagram", "queens_csc")
    assert items[0].organizer == "@queens_csc" and items[0].posted_at is not None


def test_webpage_parser_ignores_footer():
    html = ('<html><header>QUIC</header><main><div class="views-row"><h3><a href="/soup-12">Community Soup Lunch</a>'
            '</h3><p>Free bowl of soup.</p></div><div class="views-row"><h3>Chess</h3></div></main>'
            '<footer>food footer</footer></html>')
    items = webpages.parse_page(html, "https://example.org/events", "x")
    assert [i.title for i in items] == ["Community Soup Lunch"] and items[0].url == "https://example.org/soup-12"


def test_queens_jsonfeed_parser():
    items = jsonfeed.parse_feed(json.loads((FIX / "queens_feed.json").read_text(encoding="utf-8")), "queens_calendar")
    assert len(items) == 19
    dinner = next(i for i in items if "Canterbury" in i.title)
    assert dinner.start.hour == 17 and dinner.end.hour == 19 and "free of charge" in dinner.text


def test_quic_listing_parser():
    from datetime import date
    items = quic.parse_listing((FIX / "quic_upcoming.html").read_text(encoding="utf-8"), "https://quic.queensu.ca/upcoming-events",
                               "quic", date(2026, 12, 9))
    assert len(items) == 12
    assert items[0].title == "Drop-in Advising with the ISAs" and items[0].start.hour == 10
    assert items[0].url == "https://quic.queensu.ca/drop-advising-isas-905"
    detail = quic.parse_detail((FIX / "quic_detail.html").read_text(encoding="utf-8"))
    assert "hot chocolate" in detail and detail.startswith("Get into the holiday spirit")


class FakeResp:
    def __init__(self, body):
        self.text = body

    def json(self):
        return json.loads(self.text)


class FakeHttp:
    """Routes URLs to fixture files (real responses saved Dec 2026); unknown URLs fail like a network error."""

    def __init__(self):
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        if "eventscalendar/feed/json" in url:
            return FakeResp((FIX / "queens_feed.json").read_text(encoding="utf-8"))
        if url == "https://quic.queensu.ca/upcoming-events":
            return FakeResp((FIX / "quic_upcoming.html").read_text(encoding="utf-8"))
        if url == "https://quic.queensu.ca/wrap-craft-and-celebrate":
            return FakeResp((FIX / "quic_detail.html").read_text(encoding="utf-8"))
        if url.startswith("https://quic.queensu.ca/"):
            return FakeResp("<html><article><p>Drop in and talk to an advisor.</p></article></html>")
        if url == "https://www.myams.org/feed/":
            return FakeResp((FIX / "queens.rss").read_text(encoding="utf-8"))
        if "reddit.com" in url:
            return FakeResp((FIX / "reddit.json").read_text(encoding="utf-8"))
        raise ConnectionError(f"offline: {url}")


def test_end_to_end(tmp_path, monkeypatch):
    for var in ("IG_ACCESS_TOKEN", "GOOGLE_API_KEY", "REDDIT_CLIENT_ID"):
        monkeypatch.delenv(var, raising=False)
    out = tmp_path / "events.json"
    http = FakeHttp()
    doc = pipeline.run(pipeline.ROOT / "config" / "sources.yaml", out, now=NOW, http=http, cache_dir=tmp_path)
    assert json.loads(out.read_text(encoding="utf-8")) == doc

    titles = [l["title"] for l in doc["listings"]]
    # Real Queen's calendar item: free dinner with structured time and location
    dinner = next(l for l in doc["listings"] if l["title"] == "Queen's Canterbury Club Free Student Dinner")
    assert dinner["kind"] == "free_food" and dinner["start"].startswith("2026-12-15T17:00")
    assert "St. James' Anglican Church" in dinner["location"]
    assert "contact" not in json.dumps(dinner).lower()
    # Real QUIC event whose page mentions hot chocolate
    wrap = next(l for l in doc["listings"] if l["title"] == "Wrap, Craft and Celebrate!")
    assert wrap["start"].startswith("2026-12-10T17:30") and wrap["end"].startswith("2026-12-10T19:30")
    assert "food offered at the event" in wrap["reasons"]
    assert "Free BBQ outside Stauffer tomorrow at 1pm" in titles
    assert "Grad Club Coffee Break" in titles               # via the AMS news feed fixture
    # noise is filtered out
    assert not any(t.startswith(("Drop-in Advising", "Research Ethics", "Christmas Day")) for t in titles)
    assert not any("gluten" in t.lower() or "Thesis" in t for t in titles)

    bbq = next(l for l in doc["listings"] if l["title"].startswith("Free BBQ"))
    assert bbq["start"].startswith("2026-12-05T13:00") and bbq["on_campus"]
    wings = next(l for l in doc["listings"] if "Wing night" in l["title"])
    assert wings["kind"] == "deal"

    assert doc["listings"][-1]["recurring"]
    assert doc["counts"]["recurring"] == sum(len(yaml.safe_load((pipeline.ROOT / name).read_text(encoding="utf-8"))) for name in ("config/deals.yaml", "config/ontario_deals.yaml"))

    status = {s["id"]: s for s in doc["sources"]}
    assert "ams" not in status                               # disabled
    assert status["instagram"]["skipped"] and status["google"]["skipped"]
    assert any("event pages read" in n for n in status["quic"]["notes"])
    # QUIC detail pages are fetched once per unique title
    quic_pages = [c for c in http.calls if c.startswith("https://quic.queensu.ca/") and "upcoming" not in c]
    assert len(quic_pages) == len(set(quic_pages)) <= 12
    assert sum("myams.org" in c for c in http.calls) == 1   # robots.txt: one request per run


def test_instagram_runs_twice_a_day_with_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("IG_ACCESS_TOKEN", "t")
    monkeypatch.setenv("IG_USER_ID", "1")
    calls = []

    class IgHttp:
        def get(self, url, **kw):
            calls.append(url)
            return FakeResp((FIX / "instagram.json").read_text(encoding="utf-8"))

    src = {"id": "instagram", "type": "instagram", "handles": ["queens_csc"], "every_hours": 12}
    rep = pipeline.SourceReport(id="instagram", label="Instagram")
    first = pipeline.collect_source(src, IgHttp(), rep, NOW, tmp_path)
    assert len(calls) == 1 and first[0].organizer == "@queens_csc"

    rep2 = pipeline.SourceReport(id="instagram", label="Instagram")
    again = pipeline.collect_source(src, IgHttp(), rep2, NOW + timedelta(hours=3), tmp_path)
    assert len(calls) == 1 and again[0].title == first[0].title and again[0].posted_at == first[0].posted_at
    assert "next check after 12h" in rep2.notes[0]

    pipeline.collect_source(src, IgHttp(), pipeline.SourceReport(id="i", label="i"), NOW + timedelta(hours=12), tmp_path)
    assert len(calls) == 2


def test_crawl_delay_refuses_long_waits():
    import pytest
    from freefood.sources.base import Http
    h = Http(host_delays={"www.myams.org": 600})
    h._wait_for("https://www.myams.org/feed/")
    with pytest.raises(RuntimeError, match="600s"):
        h._wait_for("https://www.myams.org/other")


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
