from datetime import datetime
from freefood.dates import TZ
from freefood.sources.club_discovery import (extract_links, extract_post, extract_public_events,
                                             instagram_handle, PublicBrowser)

NOW = datetime(2026, 12, 21, tzinfo=TZ)


def test_verified_handles_and_posts():
    html = """
    <a href="https://www.instagram.com/ClubPizza/?hl=en">Pizza club</a>
    <a href="https://www.instagram.com/p/ABC123/">Post</a>
    <a href="https://www.instagram.com/accounts/login/">Log in</a>
    <a href="https://instagram.com.evil.example/club/">Fake</a>
    <p>Instagram: @student_meals</p><a href="/clubs/food">Club website</a>
    """
    accounts, posts, links = extract_links(html, "https://university.example/clubs")
    assert accounts == {"clubpizza", "student_meals"}
    assert posts == {"https://www.instagram.com/p/ABC123/"}
    assert "https://university.example/clubs/food" in links
    assert not instagram_handle("https://instagram.com/reels/")


def test_post_requires_timestamp_and_uses_caption_not_comments():
    html = """<meta property="og:description" content="Join us for a free pizza lunch tomorrow at noon!">
    <article><time datetime="2026-12-21T12:00:00-05:00"></time></article>"""
    item = extract_post(html, "https://www.instagram.com/p/ABC/", "clubs", "waterloo")
    assert item and item.posted_at.day == 21 and item.extra["campus"] == "waterloo"
    assert extract_post('<meta property="og:description" content="Free pizza">', item.url, "clubs", "waterloo") is None
    assert extract_post('<article><time datetime="2026-12-21T12:00:00-05:00"></time><p>Free pizza</p></article>',
                        item.url, "clubs", "waterloo") is None


def test_event_json_and_poster_evidence():
    html = '''
    <script type="application/ld+json">{"@type":"Event","name":"Study break",
    "description":"Free pizza lunch","startDate":"2026-12-22T12:00:00-05:00",
    "location":{"name":"Student Centre"},"url":"/events/pizza"}</script>
    <article><h2>Holiday practice Dec 22 2026</h2><img src="/poster.png"></article>
    <article><h2>Old undated club meeting</h2><p>Free food tomorrow</p></article>
    '''
    found = extract_public_events(html, "https://university.example/events", "clubs", "queens", NOW,
                                  lambda url: "Free pizza at noon")
    assert len(found) == 2
    assert found[0].url.endswith("/events/pizza") and found[0].location == "Student Centre"
    assert found[1].start.day == 22


def test_wildcard_robots_blocks_browser():
    class Response:
        text = "User-agent: *\nDisallow: /\n"
    class Http:
        def get(self, url):
            return Response()
    browser = PublicBrowser(Http())
    assert not browser.permitted("https://www.instagram.com/someclub/")

def test_free_event_with_no_food_or_drinks_is_excluded():
    from freefood.classify import classify
    assert classify("Free magic show", "No food or drinks will be provided, but students are welcome to bring their own.").kind is None
    assert classify("Free pizza night", "No food will be served.").kind is None
