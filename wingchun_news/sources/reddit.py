"""Reddit RSS feeds."""
from __future__ import annotations

import logging

from ._common import Item, parse_feed

log = logging.getLogger(__name__)

FEEDS = [
    ("https://www.reddit.com/r/wingchun/.rss", "r/wingchun", False),
    ("https://www.reddit.com/r/martialarts/.rss", "r/martialarts", True),
]


def fetch() -> list[Item]:
    items: list[Item] = []
    for url, name, filter_titles in FEEDS:
        log.info("fetching reddit: %s", name)
        items.extend(parse_feed(url, source_name=name, filter_titles=filter_titles))
    return items
