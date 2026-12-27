"""Discover verified club accounts and collect publicly accessible club announcements."""
from __future__ import annotations

import io
import ipaddress
import socket
import json
import logging
import os
import re
import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import yaml
from bs4 import BeautifulSoup

from ..classify import classify
from ..dates import TZ, extract_when, parse_structured
from ..models import RawItem
from .base import Http, SourceReport, strip_html

BOT = "LunchpinBot"
IG_HOSTS = {"instagram.com", "www.instagram.com"}
RESERVED = {"p", "reel", "reels", "stories", "explore", "accounts", "direct", "about", "developer", "legal", "share", "tv", "web"}
HANDLE = re.compile(r"^[a-zA-Z0-9_.]{1,30}$")
POST_PATH = re.compile(r"^/(?:p|reel)/[A-Za-z0-9_-]+/?$")
EVENT_PATH = re.compile(r"/(?:events?|calendar|announcements?|news)(?:/|$)", re.I)
ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger("freefood")


def clean_url(value: str) -> str:
    p = urlsplit(value)
    return urlunsplit((p.scheme, p.netloc, p.path, "", "")) if p.scheme == "https" and p.netloc else ""


def external_club_sites(html: str, base: str) -> set[str]:
    """Follow explicit club website links published by a university directory."""
    soup = BeautifulSoup(html, "html.parser")
    sites = set()
    for anchor in soup.select("a[href]"):
        text = " ".join((anchor.get_text(" ", strip=True), anchor.get("aria-label", ""), anchor.get("title", "")))
        if not re.search(r"\b(?:club website|official website|website|site web)\b", text, re.I):
            continue
        url = clean_url(urljoin(base, anchor["href"]))
        host = urlsplit(url).hostname
        if not host or host == urlsplit(base).hostname or host in IG_HOSTS:
            continue
        if host in {"facebook.com", "www.facebook.com", "linktr.ee", "discord.com", "youtube.com", "www.youtube.com"}:
            continue
        # Avoid local or private addresses from third-party directory links.
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            if all(ipaddress.ip_address(addr[4][0]).is_global for addr in addresses):
                sites.add(url)
        except (OSError, ValueError):
            continue
    return sites


def instagram_handle(value: str) -> str | None:
    p = urlsplit(value)
    parts = p.path.strip("/").split("/")
    if p.hostname not in IG_HOSTS or len(parts) != 1:
        return None
    handle = parts[0].lower()
    return handle if HANDLE.fullmatch(handle) and handle not in RESERVED else None


def extract_links(html: str, base: str) -> tuple[set[str], set[str], set[str]]:
    soup = BeautifulSoup(html, "html.parser")
    accounts, posts, links = set(), set(), set()
    for a in soup.select("a[href], blockquote[data-instgrm-permalink]"):
        value = a.get("href") or a.get("data-instgrm-permalink")
        url = clean_url(urljoin(base, value))
        if not url:
            continue
        handle = instagram_handle(url)
        if handle:
            accounts.add(handle)
        elif urlsplit(url).hostname in IG_HOSTS and POST_PATH.fullmatch(urlsplit(url).path):
            posts.add(url)
        else:
            links.add(url)
    # Some official directories print an Instagram handle without linking it.
    for handle in re.findall(r"\binstagram\s*(?:handle|account)?\s*[:–\-]?\s*@([a-zA-Z0-9_.]{1,30})", soup.get_text(" "), re.I):
        if HANDLE.fullmatch(handle) and handle.lower() not in RESERVED:
            accounts.add(handle.lower())
    for cell in soup.select("td"):
        value = cell.get_text(" ", strip=True)
        if value.startswith("@") and HANDLE.fullmatch(value[1:]):
            accounts.add(value[1:].lower())
    return accounts, posts, links


class PublicBrowser:
    """Anonymous, rate-limited browser. Never logs in or circumvents access controls."""

    def __init__(self, http: Http):
        self.http = http
        self.robots = {}
        self.last = {}
        self.playwright = self.browser = self.context = None

    def permitted(self, url: str) -> bool:
        p = urlsplit(url)
        if p.scheme != "https" or not p.hostname or p.username or p.password:
            return False
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self.robots:
            try:
                response = self.http.get(origin + "/robots.txt")
                parser = RobotFileParser()
                parser.parse(response.text.splitlines())
                self.robots[origin] = parser
            except Exception as e:
                # A missing robots file does not restrict a public site. Other failures
                # are treated as unavailable until the next scheduled run.
                status = getattr(getattr(e, "response", None), "status_code", None)
                self.robots[origin] = True if status == 404 else False
        policy = self.robots[origin]
        return policy if isinstance(policy, bool) else policy.can_fetch(BOT, url)

    def open(self, url: str):
        if not self.permitted(url):
            raise PermissionError("robots.txt does not permit this route")
        if self.context is None:
            from playwright.sync_api import sync_playwright
            self.playwright = sync_playwright().start()
            try:
                self.browser = self.playwright.chromium.launch(headless=True)
            except Exception:
                self.browser = self.playwright.chromium.launch(headless=True, channel="chrome")
            self.context = self.browser.new_context(user_agent="LunchpinBot/1.0 (+public campus event discovery)")
        host = urlsplit(url).netloc
        policy = self.robots.get("https://" + host)
        crawl_delay = policy.crawl_delay(BOT) if isinstance(policy, RobotFileParser) else None
        delay = max(3, crawl_delay or 0)
        wait = delay - (time.monotonic() - self.last.get(host, 0))
        if wait > 60:
            raise RuntimeError("Host crawl delay requires waiting until the next run")
        if wait > 0:
            time.sleep(wait)
        self.last[host] = time.monotonic()
        page = self.context.new_page()
        try:
            def guard(route):
                if route.request.is_navigation_request() and not self.permitted(route.request.url):
                    route.abort()
                elif route.request.resource_type in ("font", "media"):
                    route.abort()
                else:
                    route.continue_()
            page.route("**/*", guard)
            response = page.goto(url, wait_until="domcontentloaded", timeout=18000)
            if response is None or response.status >= 400:
                raise RuntimeError(f"HTTP {response.status if response else 'unavailable'}")
            page.wait_for_timeout(1200)
            if re.search(r"/(?:accounts/login|challenge|checkpoint)(?:/|$)", urlsplit(page.url).path):
                raise PermissionError("login or challenge required")
            return page
        except Exception:
            page.close()
            raise

    def close(self):
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()


def ocr_image(image: bytes) -> str:
    if not shutil.which("tesseract"):
        return ""
    try:
        from PIL import Image
        import pytesseract
        with Image.open(io.BytesIO(image)) as pic:
            return pytesseract.image_to_string(pic, lang="eng", timeout=10).strip()[:2000]
    except Exception:
        return ""


def extract_post(html: str, url: str, source: str, campus: str, poster: str = "") -> RawItem | None:
    """Parse only a post's own caption and timestamp, never comments or unrelated text."""
    soup = BeautifulSoup(html, "html.parser")
    caption = soup.select_one('meta[property="og:description"]')
    text = caption.get("content", "") if caption else ""
    if not text:
        node = soup.select_one("article h1, article [data-testid='post-caption'], article [itemprop='caption']")
        text = node.get_text(" ", strip=True) if node else ""
    text = (text + "\n" + poster).strip()
    stamp = soup.select_one("article time[datetime], time[datetime]")
    posted = parse_structured(stamp.get("datetime")) if stamp else None
    if not posted or not classify("", text).kind:
        return None
    return RawItem(source=source, title=text.splitlines()[0][:120], text=text, url=url,
                   posted_at=posted, extra={"campus": campus})


def extract_public_events(html: str, url: str, source: str, campus: str, now: datetime, poster_reader=None) -> list[RawItem]:
    """Use structured events or individual dated article cards on public club pages."""
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            obj = json.loads(script.string or "")
        except ValueError:
            continue
        queue = obj if isinstance(obj, list) else [obj]
        while queue:
            event = queue.pop()
            if not isinstance(event, dict):
                continue
            queue.extend(event.get("@graph", []))
            types = event.get("@type", [])
            if isinstance(types, str):
                types = [types]
            if "Event" not in types and not any(t.endswith("Event") for t in types):
                continue
            if "cancel" in str(event.get("eventStatus", "")).lower():
                continue
            title = strip_html(event.get("name", ""))
            body = strip_html(event.get("description", ""))
            start = parse_structured(event.get("startDate"))
            if not start or not classify(title, body).kind:
                continue
            place = event.get("location") or {}
            location = place.get("name", "") if isinstance(place, dict) else str(place)
            event_url = clean_url(urljoin(url, event.get("url") or url))
            if event_url:
                items.append(RawItem(source=source, title=title, text=body, url=event_url, start=start,
                                     end=parse_structured(event.get("endDate")), location=location,
                                     extra={"campus": campus, "all_day": len(str(event.get("startDate"))) == 10}))
    # WordPress event detail pages sometimes publish malformed JSON-LD. Their
    # visible schedule, description and venue are independent structured evidence.
    for node in soup.select(".tribe-events-single"):
        heading = node.select_one(".tribe-events-single-event-title")
        schedule = node.select_one(".tribe-events-schedule")
        description = node.select_one(".tribe-events-single-event-description")
        if not (heading and schedule and description):
            continue
        title = heading.get_text(" ", strip=True)
        text = description.get_text(" ", strip=True)
        if poster_reader and not classify(title, text).kind:
            for image in description.select("img[src]")[:2]:
                text += "\n" + poster_reader(urljoin(url, image["src"]))
        if not classify(title, text).kind:
            continue
        schedule_text = schedule.get_text(" ", strip=True)
        start, all_day = extract_when(schedule_text, now)
        if not start:
            continue
        venue = node.select_one(".tribe-venue")
        items.append(RawItem(source=source, title=title, text=text, url=url, start=start,
                             location=venue.get_text(" ", strip=True) if venue else "",
                             extra={"campus": campus, "all_day": all_day}))
    for node in soup.select("article, .event-card, .tribe-events-calendar-list__event, blockquote.instagram-media")[:30]:
        heading = node.select_one("h1, h2, h3, h4")
        text = node.get_text(" ", strip=True)
        title = heading.get_text(" ", strip=True) if heading else text[:120]
        stamp = node.select_one("time[datetime]")
        posted = parse_structured(stamp.get("datetime")) if stamp else None
        # Relative text is unsafe without a publication timestamp.
        if poster_reader and not classify(title, text).kind:
            for img in node.select("img[src]")[:2]:
                text += "\n" + poster_reader(urljoin(url, img["src"]))
        if not posted and not re.search(r"\b20\d{2}\b", text):
            continue
        if not classify(title, text).kind:
            continue
        start, all_day = extract_when(text, posted or now)
        if not start:
            continue
        link = node.select_one("h2 a[href], h3 a[href], a[href]")
        event_url = clean_url(urljoin(url, node.get("data-instgrm-permalink") or (link["href"] if link else url)))
        if event_url:
            items.append(RawItem(source=source, title=title, text=text, url=event_url,
                                 posted_at=posted, start=start, extra={"campus": campus, "all_day": all_day}))
    unique = {}
    for item in items:
        unique.setdefault((item.url, item.start, item.title), item)
    return list(unique.values())


def read_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_state(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def collect(cfg: dict, http: Http, report: SourceReport) -> list[RawItem]:
    if not isinstance(http, Http):
        report.skipped = "Public discovery uses the live HTTP client"
        return []
    now = datetime.now(TZ)
    config_path = Path(cfg.get("registry", ROOT / "config" / "club_directories.yaml"))
    registry_path = Path(cfg.get("state_dir", ROOT / "data" / "cache")) / "club_registry.json"
    state_path = registry_path.with_name("club_scan_state.json")
    source_config = yaml.safe_load(config_path.read_text(encoding="utf-8-sig"))
    directories = source_config["campuses"]
    registry = read_state(registry_path)
    scan = read_state(state_path)
    browser = PublicBrowser(http)
    findings = []
    errors = []
    pages = 0
    deadline = time.monotonic() + int(cfg.get("max_run_seconds", 300))
    try:
        # Seed from the existing verified account configuration, preserving provenance.
        existing = yaml.safe_load((ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))
        for src in existing["sources"]:
            if src["type"] != "instagram":
                continue
            campus = src.get("campus", "queens")
            for handle in src.get("handles", []):
                registry.setdefault(f"{campus}:{handle.lower()}", {"campus": campus, "handle": handle.lower(),
                                    "discovered_from": "config/sources.yaml"})
        for campus, group in source_config.get("verified_accounts", {}).items():
            for handle in group["handles"]:
                registry.setdefault(f"{campus}:{handle}", {"campus": campus, "handle": handle,
                                    "discovered_from": group["source"]})
        # Visit a bounded rotating set of official directories and public detail pages.
        jobs = [(campus, url) for campus, urls in directories.items() for url in urls]
        cursor = int(scan.get("directory_cursor", 0)) % max(1, len(jobs))
        limit = min(len(jobs), int(cfg.get("directories_per_run", 8)))
        attempted = 0
        for offset in range(limit):
            if time.monotonic() >= deadline:
                break
            attempted += 1
            campus, url = jobs[(cursor + offset) % len(jobs)]
            log.info("club directory %s: %s", campus, url)
            try:
                if not browser.permitted(url):
                    errors.append(f"{campus}: directory restricted")
                    continue
                response = http.get(url)
                html = response.text
                accounts, posts, links = extract_links(html, url)
                if not accounts and campus in cfg.get("render_campuses", []):
                    page = browser.open(url)
                    try:
                        html = page.content()
                    finally:
                        page.close()
                    accounts, posts, links = extract_links(html, url)
                pages += 1
                for handle in accounts:
                    record = registry.setdefault(f"{campus}:{handle}", {"campus": campus, "handle": handle, "discovered_from": url})
                    if record["discovered_from"] == "config/sources.yaml":
                        record["discovered_from"] = url
                # Collect events from official directory pages and enqueue club detail/event links.
                findings.extend(extract_public_events(html, url, cfg["id"], campus, now))
                candidates = [link for link in links if urlsplit(link).hostname == urlsplit(url).hostname
                              and (EVENT_PATH.search(urlsplit(link).path) or re.search(r"/(?:club|clubs|organization|group)/[^/]+", urlsplit(link).path, re.I))]
                candidates.extend(external_club_sites(html, url))
                for link in sorted(set(candidates)):
                    if link != clean_url(url):
                        scan.setdefault("public_pages", {})[f"{campus}:{link}"] = {"campus": campus, "url": link}
            except Exception as e:
                errors.append(f"{campus}: {type(e).__name__}")
        scan["directory_cursor"] = (cursor + attempted) % max(1, len(jobs))
        # Public club event sources are revisited on rotation, independently of Instagram.
        public_pages = sorted(scan.get("public_pages", {}).values(), key=lambda x: x.get("checked", ""))
        for record in public_pages[:int(cfg.get("club_pages_per_run", 16))]:
            if time.monotonic() >= deadline:
                break
            record["checked"] = now.isoformat()
            try:
                url, campus = record["url"], record["campus"]
                if not browser.permitted(url):
                    continue
                html = http.get(url).text
                pages += 1
                accounts, _, links = extract_links(html, url)
                for handle in accounts:
                    record = registry.setdefault(f"{campus}:{handle}", {"campus": campus, "handle": handle, "discovered_from": url})
                    if record["discovered_from"] == "config/sources.yaml":
                        record["discovered_from"] = url
                def poster_reader(image_url):
                    if time.monotonic() >= deadline:
                        return ""
                    if urlsplit(image_url).hostname != urlsplit(url).hostname or not browser.permitted(image_url):
                        return ""
                    try:
                        content = bytearray()
                        with http.get(image_url, stream=True) as response:
                            for chunk in response.iter_content(65536):
                                content.extend(chunk)
                                if len(content) > 5_000_000:
                                    return ""
                        return ocr_image(content)
                    except Exception:
                        return ""
                findings.extend(extract_public_events(html, url, cfg["id"], campus, now, poster_reader))
                for link in links:
                    if urlsplit(link).hostname == urlsplit(url).hostname and EVENT_PATH.search(urlsplit(link).path) and link != url:
                        scan.setdefault("public_pages", {}).setdefault(f"{campus}:{link}", {"campus": campus, "url": link})
            except Exception as e:
                errors.append(f"{record['campus']}: {type(e).__name__}")
        # Only browse profiles when the site's published crawler rules permit it.
        permitted = browser.permitted("https://www.instagram.com/")
        scanned = 0
        api_configured = bool(os.getenv("IG_ACCESS_TOKEN") and os.getenv("IG_USER_ID"))
        if api_configured and not permitted:
            # The supported API can monitor newly discovered accounts that the
            # original per-campus manual lists do not yet contain.
            from .instagram import collect as collect_api
            for record in sorted(registry.values(), key=lambda r: r.get("checked", ""))[:int(cfg.get("profiles_per_run", 12))]:
                if time.monotonic() >= deadline:
                    break
                record["checked"] = now.isoformat()
                api_report = SourceReport(report.id, report.label)
                items = collect_api({"id": cfg["id"], "handles": [record["handle"]], "posts_per_account": 8}, http, api_report)
                if api_report.notes:
                    errors.extend(api_report.notes[:1])
                else:
                    scanned += 1
                for item in items:
                    if classify(item.title, item.text).kind:
                        item.extra["campus"] = record["campus"]
                        findings.append(item)
            report.notes.append("Authorized Instagram API used for newly discovered profiles")
        if permitted:
            for record in sorted(registry.values(), key=lambda r: r.get("checked", ""))[:int(cfg.get("profiles_per_run", 12))]:
                if time.monotonic() >= deadline:
                    break
                record["checked"] = now.isoformat()
                try:
                    page = browser.open("https://www.instagram.com/" + record["handle"] + "/")
                    try:
                        _, posts, _ = extract_links(page.content(), page.url)
                    finally:
                        page.close()
                    scanned += 1
                    for url in sorted(posts)[:int(cfg.get("posts_per_profile", 5))]:
                        if url in scan.get("seen_posts", {}):
                            continue
                        page = browser.open(url)
                        try:
                            poster = ""
                            for img in page.locator("article img").all()[:3]:
                                try:
                                    poster += "\n" + ocr_image(img.screenshot(timeout=3000))
                                except Exception:
                                    pass
                            item = extract_post(page.content(), url, cfg["id"], record["campus"], poster)
                            if item:
                                item.organizer = "@" + record["handle"]
                                findings.append(item)
                            scan.setdefault("seen_posts", {})[url] = now.isoformat()
                        finally:
                            page.close()
                except Exception as e:
                    errors.append(f"@{record['handle']}: {type(e).__name__}")
                    if isinstance(e, PermissionError) or "429" in str(e):
                        break
        elif not api_configured:
            report.notes.append("Instagram automatic profile access restricted by robots.txt; public club websites continue")
        report.notes.append(f"{len(registry)} accounts in {len({r['campus'] for r in registry.values()})} campuses; {scanned} profiles and {pages} public pages checked")
        report.notes.extend(errors[:15])
        report.ok = pages > 0 or scanned > 0
        if not report.ok:
            report.error = "No public pages could be collected on this run"
        # Keep only food announcements (no general captions) and prevent temporary
        # directory rotation or outages from removing future events.
        cached = read_state(registry_path.with_name("club_food_items.json"))
        for item in findings:
            key = f"{item.extra.get('campus')}:{item.url}:{item.start or item.posted_at}"
            d = dict(item.__dict__)
            for field in ("start", "end", "posted_at"):
                d[field] = d[field].isoformat() if d[field] else None
            cached[key] = d
        out = []
        for key, saved in list(cached.items()):
            d = dict(saved)
            for field in ("start", "end", "posted_at"):
                d[field] = parse_structured(d.get(field))
            when = d["end"] or d["start"] or d["posted_at"]
            if not when or when < now - timedelta(days=4):
                del cached[key]
                continue
            out.append(RawItem(**d))
        scan["seen_posts"] = {k:v for k,v in scan.get("seen_posts", {}).items()
                              if (parse_structured(v) or now) > now - timedelta(days=45)}
        write_state(registry_path, registry)
        if not cfg.get("state_dir"):
            counts = {campus: 0 for campus in directories}
            for record in registry.values():
                counts[record["campus"]] = counts.get(record["campus"], 0) + 1
            write_state(ROOT / "public" / "data" / "club-accounts.json", {
                "generated_at": now.isoformat(),
                "instagram_public_access": permitted,
                "profiles_checked_this_run": scanned,
                "public_pages_checked_this_run": pages,
                "counts": counts,
                "accounts": [{"campus": record["campus"], "handle": record["handle"],
                              "discovered_from": record["discovered_from"]} for record in
                             sorted(registry.values(), key=lambda r: (r["campus"], r["handle"]))],
            })
        write_state(state_path, scan)
        write_state(registry_path.with_name("club_food_items.json"), cached)
        return out
    finally:
        browser.close()
