"""Render new items into an HTML email digest."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .sources._common import Item

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"


def _relative_time(dt: datetime | None, now: datetime | None = None) -> str:
    if not dt:
        return ""
    now = now or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = now - dt
    secs = int(diff.total_seconds())
    if secs < 0:
        return "just now"
    if secs < 60:
        return f"{secs}s ago"
    mins = secs // 60
    if mins < 60:
        return f"{mins}m ago"
    hours = mins // 60
    if hours < 48:
        return f"{hours}h ago"
    days = hours // 24
    if days < 14:
        return f"{days}d ago"
    weeks = days // 7
    if weeks < 8:
        return f"{weeks}w ago"
    return dt.strftime("%b %d, %Y")


def _group_by_source(items: Iterable[Item]) -> list[tuple[str, list[Item]]]:
    groups: dict[str, list[Item]] = {}
    for it in items:
        groups.setdefault(it.source, []).append(it)
    # Sort items in each group by published desc
    for src in groups:
        groups[src].sort(key=lambda x: x.published or datetime.min.replace(tzinfo=timezone.utc),
                         reverse=True)
    # Stable display order: known sources first
    preferred = ["Google News", "YouTube / Video", "r/wingchun", "r/martialarts"]
    ordered: list[tuple[str, list[Item]]] = []
    for name in preferred:
        if name in groups:
            ordered.append((name, groups.pop(name)))
    for name in sorted(groups):
        ordered.append((name, groups[name]))
    return ordered


def render_digest(items: list[Item], *, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["relative_time"] = _relative_time
    template = env.get_template("digest.html.j2")
    grouped = _group_by_source(items)
    return template.render(
        items=items,
        grouped=grouped,
        total=len(items),
        generated_at=now,
        date_label=now.strftime("%A, %B %-d, %Y"),
    )
