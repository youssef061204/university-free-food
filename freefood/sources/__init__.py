"""Source adapters. Each exposes collect(cfg, http, report) -> list[RawItem]."""
from . import ams, deals, google_cse, instagram, jsonfeed, quic, reddit, rss, webpages

ADAPTERS = {
    "rss": rss.collect,
    "jsonfeed": jsonfeed.collect,
    "quic": quic.collect,
    "tribe_events": ams.collect,
    "reddit": reddit.collect,
    "instagram": instagram.collect,
    "google_cse": google_cse.collect,
    "webpage": webpages.collect,
    "deals": deals.collect,
}
