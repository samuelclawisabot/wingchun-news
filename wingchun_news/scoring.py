"""Heuristic 'usefulness' scoring for Wing Chun digest items.

Returns a float score where higher = more useful to a Wing Chun practitioner.

Signals (all heuristic, intentionally simple):
  + Title contains genuine Wing Chun terminology (large positive).
  + Topic words: technique names, drills, principles, lineage masters.
  + Source signal: Reddit r/wingchun (community), known blogs > random news.
  + Question/help posts on r/wingchun get a small bump (community engagement).
  + Recent items get a small recency bump.
  - Off-topic hits where 'Wing/Tsun/Chun' is a person's name (e.g.
    footballer "Tsun-Wing Lam" on Transfermarkt) get a strong penalty.
  - Pure listicles / generic 'best martial arts' content get a small penalty.
  - Items with no Wing Chun term in the title at all get penalized.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .sources._common import Item, WING_CHUN_TERMS

# Topics that suggest substantive Wing Chun content.
TECHNIQUE_TERMS = [
    "siu nim tao", "siu lim tao", "chum kiu", "biu tze", "biu jee",
    "mook jong", "wooden dummy", "chi sao", "chi sau", "lat sao",
    "centerline", "centre line", "pak sao", "tan sao", "bong sao",
    "fook sao", "lap sao", "punch", "kick", "footwork", "stance",
    "form", "drill", "principle", "structure", "energy",
]

LINEAGE_TERMS = [
    "ip man", "yip man", "bruce lee", "wong shun leung", "william cheung",
    "leung ting", "moy yat", "samuel kwok", "ho kam ming", "augustine fong",
    "leung sheung", "chu shong tin", "ng mui", "wing chun history",
]

INSTRUCTIONAL_TERMS = [
    "how to", "tutorial", "lesson", "training", "guide", "explained",
    "breakdown", "analysis", "demonstration", "demo", "tips", "review",
    "beginner", "advanced", "fundamentals", "essentials",
]

QUESTION_TERMS = [
    "question", "advice", "help", "looking for", "recommend", "should i",
    "what is", "what's", "anyone", "anybody", "thoughts on",
]

# Strong penalties: when 'Tsun' or 'Wing' is part of a personal name etc.
OFFTOPIC_PATTERNS = [
    r"\btransfermarkt\b",
    r"\bfootballer\b",
    r"\bfootball player\b",
    r"\bsoccer player\b",
    r"\bgoals?\b.*\bclub\b",
    r"\bseo\b.*\b(stocks?|shares?)\b",
    r"\bstock(?:s|holders?)\b",
    r"\bobituary\b",
    r"\barrested\b",
]

LISTICLE_PATTERNS = [
    r"\b(?:top|best)\s+\d+\s+(?:martial arts?|kung fu|fighting styles?)\b",
    r"\b\d+\s+reasons?\b",
]

# Commerce / product listings. These are excluded from the Top 10 entirely
# and surfaced in their own "Gear & Shop" section instead.
COMMERCE_PATTERNS = [
    r"\bbuy\s+(?:now|today)\b",
    r"\bfor\s+sale\b",
    r"\bon\s+sale\b",
    r"\bdiscount(?:ed|s)?\b",
    r"\b\$\s?\d",
    r"\bUSD\b",
    r"\bcoupon\b",
    r"\bdeal\b",
    r"\bpromo\b",  # 'promo' but not 'promotion' (too generic in articles)
    r"\bshop(?:ping)?\b",
    r"\bshipping\b",
    r"\border\s+(?:now|online|today)\b",
    r"\bin\s+stock\b",
    r"\bavailable\s+(?:now|online)\b",
    r"\bproduct\b",
    # Common gear keywords that almost always indicate a product listing.
    r"\btraining\s+(?:dummy|bag|pad)\b",
    r"\bwooden\s+dummy\s+(?:for|\u2013|-)\b",
    r"\bpunch(?:ing)?\s+bag\b",
    r"\bsand\s+bag\b",
    r"\bcanvas\s+bag\b",
    r"\bspring[- ]arm\b",
    r"\bhandmade\b.*\b(?:dummy|bag|pad)\b",
]

# Domains that are pure storefronts. Any URL on these never qualifies as a
# 'useful' top pick.
COMMERCE_DOMAINS = (
    "amazon.", "ebay.", "etsy.", "alibaba.", "aliexpress.",
    "shopify.", "walmart.", "shop.", "store.", "shopee.",
    "everythingwingchun.com",
)


def _has_any(text: str, needles) -> bool:
    return any(n in text for n in needles)


def _count_any(text: str, needles) -> int:
    return sum(1 for n in needles if n in text)


def is_commerce(item: Item) -> bool:
    """True if the item looks like a product listing / gear-for-sale post."""
    blob = f"{(item.title or '').lower()} {(item.summary or '').lower()}"
    url = (item.url or "").lower()
    for dom in COMMERCE_DOMAINS:
        if dom in url:
            return True
    for pat in COMMERCE_PATTERNS:
        if re.search(pat, blob):
            return True
    return False


def score_item(item: Item, *, now: datetime | None = None) -> float:
    now = now or datetime.now(timezone.utc)
    title = (item.title or "").lower()
    summary = (item.summary or "").lower()
    blob = f"{title} {summary}"
    score = 0.0

    # Topic relevance: must mention wing chun-ish terminology somewhere.
    if _has_any(title, WING_CHUN_TERMS):
        score += 4.0
    elif _has_any(blob, WING_CHUN_TERMS):
        score += 1.5
    else:
        score -= 2.5  # ambient hit, probably noise

    score += 1.2 * _count_any(blob, TECHNIQUE_TERMS)
    score += 0.9 * _count_any(blob, LINEAGE_TERMS)
    score += 0.7 * _count_any(title, INSTRUCTIONAL_TERMS)

    # Community engagement: question posts get a small bump on r/wingchun.
    if item.source == "r/wingchun":
        score += 1.0
        if _has_any(title, QUESTION_TERMS):
            score += 0.6

    # Source quality bumps.
    if item.source == "r/wingchun":
        score += 0.5
    elif item.source == "Google News":
        score += 0.0
    elif item.source == "YouTube / Video":
        score += 0.3
    elif item.source == "r/martialarts":
        # already filtered to wing-chun titles in source module
        score += 0.2
    elif item.source.lower().startswith("blog"):
        score += 0.4

    # Penalties for false-positive name collisions / clickbait.
    for pat in OFFTOPIC_PATTERNS:
        if re.search(pat, blob):
            score -= 4.0
            break
    for pat in LISTICLE_PATTERNS:
        if re.search(pat, title):
            score -= 1.0
            break

    # Recency bump: 0..1 over the last 7 days, then decays.
    if item.published:
        pub = item.published
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        age_h = max(0.0, (now - pub).total_seconds() / 3600.0)
        if age_h <= 24:
            score += 1.0
        elif age_h <= 72:
            score += 0.6
        elif age_h <= 168:
            score += 0.3

    # Slight bump for items with a real summary (vs bare title).
    if summary and len(summary) >= 60:
        score += 0.3

    return score


def top_n(items: list[Item], n: int = 10, *,
          now: datetime | None = None) -> list[tuple[Item, float]]:
    """Return up to n items as (item, score) tuples, highest score first.

    Commerce / product-listing items are excluded from this list entirely
    (use `commerce_items()` to surface them in a separate section).
    Ties broken by most recent published date.
    """
    now = now or datetime.now(timezone.utc)
    scored = [
        (it, score_item(it, now=now))
        for it in items
        if not is_commerce(it)
    ]
    scored.sort(
        key=lambda x: (
            x[1],
            x[0].published or datetime.min.replace(tzinfo=timezone.utc),
        ),
        reverse=True,
    )
    return scored[:n]


def commerce_items(items: list[Item]) -> list[Item]:
    """Return items that look like products/gear, sorted by published date."""
    out = [it for it in items if is_commerce(it)]
    out.sort(
        key=lambda x: x.published or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return out
