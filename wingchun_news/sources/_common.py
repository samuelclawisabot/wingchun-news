"""Shared helpers for source modules."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

import feedparser
from bs4 import BeautifulSoup
from dateutil import parser as dateparser

log = logging.getLogger("wingchun_news.sources")

WING_CHUN_TERMS = [
    "wing chun", "wing tsun", "ving tsun", "wingchun", "wingtsun",
    "vingtsun", "wing-chun", "wing-tsun", "yong chun", "weng chun",
]

UTM_PREFIXES = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "_ga")


@dataclass
class Item:
    title: str
    url: str
    source: str
    published: Optional[datetime] = None
    summary: str = ""
    extra: dict = field(default_factory=dict)


def normalize_url(url: str) -> str:
    """Strip tracking params and lowercase host for dedup."""
    if not url:
        return url
    try:
        p = urlparse(url)
        q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if not any(k.lower().startswith(pref) for pref in UTM_PREFIXES)]
        new = p._replace(
            netloc=p.netloc.lower(),
            query=urlencode(q),
            fragment="",
        )
        return urlunparse(new)
    except Exception:
        return url


def title_contains_wingchun(title: str) -> bool:
    if not title:
        return False
    t = title.lower()
    return any(term in t for term in WING_CHUN_TERMS)


def clean_summary(html_or_text: str, max_len: int = 280) -> str:
    if not html_or_text:
        return ""
    try:
        soup = BeautifulSoup(html_or_text, "html.parser")
        text = soup.get_text(" ", strip=True)
    except Exception:
        text = html_or_text
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def parse_date(value) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = dateparser.parse(str(value))
        if dt and not dt.tzinfo:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def parse_feed(url: str, source_name: str, *, filter_titles: bool = False,
               timeout: int = 20) -> list[Item]:
    """Parse an RSS/Atom feed into Item list."""
    try:
        # feedparser supports a request_headers kwarg in modern versions
        feed = feedparser.parse(url, request_headers={
            "User-Agent": "wingchun-news-aggregator/0.1 (+https://example.local)"
        })
    except Exception as e:
        log.warning("feedparser failed for %s: %s", url, e)
        return []

    if getattr(feed, "bozo", False) and not feed.entries:
        log.warning("feed had errors and no entries: %s (%s)", url,
                    getattr(feed, "bozo_exception", ""))
        return []

    items: list[Item] = []
    for entry in feed.entries:
        title = getattr(entry, "title", "").strip()
        link = getattr(entry, "link", "").strip()
        if not title or not link:
            continue
        if filter_titles and not title_contains_wingchun(title):
            continue
        published = parse_date(
            getattr(entry, "published", None)
            or getattr(entry, "updated", None)
        )
        summary_raw = (
            getattr(entry, "summary", "")
            or (entry.get("content", [{}])[0].get("value", "")
                if isinstance(getattr(entry, "content", None), list) else "")
        )
        items.append(Item(
            title=title,
            url=normalize_url(link),
            source=source_name,
            published=published,
            summary=clean_summary(summary_raw),
        ))
    return items
