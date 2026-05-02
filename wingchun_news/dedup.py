"""Deduplication: URL-exact + fuzzy title against last 30 days."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from rapidfuzz import fuzz

from .sources._common import Item

log = logging.getLogger(__name__)

WINDOW_DAYS = 30
FUZZY_THRESHOLD = 88


def _normalize_title(title: str) -> str:
    t = title.lower()
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def load_seen(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except Exception as e:
        log.warning("could not load seen.json (%s); starting fresh", e)
        return {}


def save_seen(path: Path, seen: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, indent=2, sort_keys=True))


def prune_old(seen: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=WINDOW_DAYS)
    pruned = {}
    for url, info in seen.items():
        try:
            first_seen = datetime.fromisoformat(info["first_seen"])
            if first_seen.tzinfo is None:
                first_seen = first_seen.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if first_seen >= cutoff:
            pruned[url] = info
    return pruned


def filter_new(items: Iterable[Item], seen: dict) -> tuple[list[Item], dict]:
    """Return (new_items, updated_seen)."""
    now_iso = datetime.now(timezone.utc).isoformat()
    seen = dict(seen)  # copy
    existing_titles = [info.get("normalized_title", "") for info in seen.values()
                       if info.get("normalized_title")]

    new_items: list[Item] = []
    for it in items:
        if it.url in seen:
            continue
        norm = _normalize_title(it.title)
        is_dup = False
        if norm:
            for prev in existing_titles:
                if not prev:
                    continue
                score = fuzz.token_set_ratio(norm, prev)
                if score >= FUZZY_THRESHOLD:
                    is_dup = True
                    break
        if is_dup:
            log.debug("fuzzy dup skipped: %s", it.title)
            continue
        # Accept
        seen[it.url] = {
            "title": it.title,
            "first_seen": now_iso,
            "normalized_title": norm,
            "source": it.source,
        }
        existing_titles.append(norm)
        new_items.append(it)
    return new_items, seen
