"""Wing Chun blog RSS feeds (best-effort; gracefully fails)."""
from __future__ import annotations

import logging

from ._common import Item, parse_feed

log = logging.getLogger(__name__)

# Best-effort feed candidates. These may or may not exist; we attempt and skip.
CANDIDATES = [
    ("https://wingchunlife.com/feed/", "Wing Chun Life"),
    ("https://wingchunlife.com/rss", "Wing Chun Life"),
    ("https://www.wingchunnews.com/feed/", "Wing Chun News"),
    ("https://wingchunnews.com/feed/", "Wing Chun News"),
    ("https://www.wingchunillustrated.com/feed/", "Wing Chun Illustrated"),
    ("https://everythingwingchun.com/blog/feed/", "Everything Wing Chun"),
]


def fetch() -> tuple[list[Item], list[str]]:
    """Return (items, failed_source_labels)."""
    items: list[Item] = []
    seen_names: set[str] = set()
    failed: list[str] = []
    for url, name in CANDIDATES:
        if name in seen_names:
            continue
        log.info("trying blog feed: %s (%s)", name, url)
        result = parse_feed(url, source_name=name)
        if result:
            seen_names.add(name)
            items.extend(result)
        else:
            failed.append(f"{name} <{url}>")
    return items, failed
