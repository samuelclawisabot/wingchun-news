"""Render new items into an HTML email digest."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .scoring import commerce_items, top_n
from .sender import _load_dotenv
from .sources._common import Item
from .summarizer import rank_and_summarize

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"

TOP_N = 10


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


def _build_summary(items: list[Item], grouped, top_picks) -> str:
    """One-paragraph plain-English summary of today's digest."""
    if not items:
        return "No new Wing Chun coverage landed in the feeds today."
    total = len(items)
    src_counts = [(name, len(its)) for name, its in grouped]
    src_counts.sort(key=lambda x: x[1], reverse=True)
    parts = [
        f"{total} new item{'s' if total != 1 else ''} across "
        f"{len(grouped)} source{'s' if len(grouped) != 1 else ''}."
    ]
    if src_counts:
        bits = [f"{n} from {name}" for name, n in src_counts[:3]]
        parts.append("Heaviest activity: " + ", ".join(bits) + ".")
    if top_picks:
        lead = top_picks[0][0]
        parts.append(
            f"Top pick today: \u201c{lead.title}\u201d ({lead.source})."
        )
    return " ".join(parts)


def render_digest(items: list[Item], *, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["relative_time"] = _relative_time
    template = env.get_template("digest.html.j2")
    grouped = _group_by_source(items)
    gear_items = commerce_items(items)

    # Heuristic ranker is the fallback. Drop commerce so neither path can
    # surface a product listing in the Top 10.
    non_commerce = [it for it in items if it not in gear_items]
    heuristic_top = top_n(items, n=TOP_N, now=now)  # already filters commerce

    # Make sure GEMINI_API_KEY is loaded from .env before calling the LLM.
    _load_dotenv(Path(__file__).resolve().parent.parent)

    fallback_summary = _build_summary(
        items, grouped, heuristic_top
    )
    summary = fallback_summary
    summary_source = "fallback"
    summary_error: str | None = None

    # top_picks is a list of (item, reason_or_empty_str)
    top_picks: list[tuple[Item, str]] = [
        (it, "") for it, _ in heuristic_top
    ]
    ranking_source = "heuristic"

    if non_commerce:
        llm_picks, llm_summary, err = rank_and_summarize(non_commerce)
        if llm_picks:
            top_picks = llm_picks
            ranking_source = "gemini"
        if llm_summary:
            summary = llm_summary
            summary_source = "gemini"
        if err and not (llm_picks and llm_summary):
            summary_error = err

    return template.render(
        items=items,
        grouped=grouped,
        total=len(items),
        generated_at=now,
        date_label=now.strftime("%A, %B %-d, %Y"),
        top_picks=top_picks,
        ranking_source=ranking_source,
        gear_items=gear_items,
        summary=summary,
        summary_source=summary_source,
        summary_error=summary_error,
    )
