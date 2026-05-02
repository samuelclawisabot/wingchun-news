"""Google News RSS for Wing Chun queries."""
from __future__ import annotations

import logging
from urllib.parse import quote_plus

from ._common import Item, parse_feed

log = logging.getLogger(__name__)

QUERIES = ["Wing Chun", "Wing Tsun", "Ving Tsun"]


def _gn_url(query: str) -> str:
    return (
        f"https://news.google.com/rss/search?q={quote_plus(query)}"
        f"&hl=en-US&gl=US&ceid=US:en"
    )


def fetch() -> list[Item]:
    items: list[Item] = []
    seen_urls: set[str] = set()
    for q in QUERIES:
        url = _gn_url(q)
        log.info("fetching google news: %s", q)
        for it in parse_feed(url, source_name="Google News"):
            if it.url in seen_urls:
                continue
            seen_urls.add(it.url)
            it.extra["query"] = q
            items.append(it)
    return items
