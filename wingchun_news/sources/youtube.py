"""YouTube coverage via Google News (videos search)."""
from __future__ import annotations

import logging
from urllib.parse import quote_plus

from ._common import Item, parse_feed

log = logging.getLogger(__name__)

# Google News has a "video" subset via &tbm=vid in regular search but the RSS
# endpoint doesn't expose that. Easiest reliable path: use Google News RSS with
# YouTube-biased queries. Items that come from youtube.com will get tagged.
QUERIES = ["Wing Chun youtube", "Wing Tsun video", "Ving Tsun training video"]


def _gn_url(query: str) -> str:
    return (
        f"https://news.google.com/rss/search?q={quote_plus(query)}"
        f"&hl=en-US&gl=US&ceid=US:en"
    )


def fetch() -> list[Item]:
    items: list[Item] = []
    seen: set[str] = set()
    for q in QUERIES:
        log.info("fetching youtube/video coverage: %s", q)
        for it in parse_feed(_gn_url(q), source_name="YouTube / Video"):
            if it.url in seen:
                continue
            seen.add(it.url)
            it.extra["query"] = q
            items.append(it)
    return items
