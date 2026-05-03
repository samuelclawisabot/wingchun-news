"""LLM-generated digest summary via Google Gemini, with graceful fallback.

Uses the Gemini REST API directly (no extra SDK dep). On success returns the
summary text and `error=None`; on any failure returns `(None, error_string)`
so the caller can fall back to the heuristic summary and surface the error
to the reader.

Env: GEMINI_API_KEY (loaded from .env via sender._load_dotenv).
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Iterable

from .sources._common import Item

log = logging.getLogger(__name__)

# Gemini Flash is fast + free-tier friendly; plenty for a daily summary.
DEFAULT_MODEL = "gemini-2.5-flash"
ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent?key={key}"
)
MAX_ITEMS_FOR_PROMPT = 40
REQUEST_TIMEOUT = 25  # seconds


SYSTEM_INSTRUCTIONS = (
    "You write the opening summary for a daily Wing Chun news email. "
    "Tone: warm, knowledgeable, lightly enthusiastic; like a senior student "
    "writing to fellow practitioners. Plain prose, no markdown, no bullet "
    "lists, no headings, no emojis. 2 to 4 sentences (60-110 words). "
    "Highlight the most genuinely useful 2-3 items by topic (a technique "
    "discussion, a community question, a notable video, a lineage piece, "
    "etc.) without listing every source. Do not invent items, links, or "
    "facts not present in the input. Do not start with greetings like "
    "'Hello' or 'Today'. End with a short forward-looking line."
)


def _format_items_for_prompt(items: list[Item]) -> str:
    lines = []
    for i, it in enumerate(items[:MAX_ITEMS_FOR_PROMPT], 1):
        summary = (it.summary or "").strip().replace("\n", " ")
        if len(summary) > 220:
            summary = summary[:217].rstrip() + "..."
        lines.append(
            f"{i}. [{it.source}] {it.title}"
            + (f" — {summary}" if summary else "")
        )
    return "\n".join(lines)


def _post_json(url: str, payload: dict, timeout: int = REQUEST_TIMEOUT) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _extract_text(response: dict) -> str:
    try:
        cand = response["candidates"][0]
    except (KeyError, IndexError, TypeError) as e:
        raise ValueError(f"no candidates in response: {response}") from e
    # Gemini may return a finishReason + safety block with no text.
    parts = cand.get("content", {}).get("parts", []) or []
    text_parts = [p.get("text", "") for p in parts if p.get("text")]
    if not text_parts:
        finish = cand.get("finishReason", "unknown")
        raise ValueError(f"empty response (finishReason={finish})")
    return "".join(text_parts).strip()


def generate_summary(items: list[Item], *,
                     model: str = DEFAULT_MODEL,
                     ) -> tuple[str | None, str | None]:
    """Return (summary, error). Exactly one is non-None.

    Caller should fall back to heuristic summary when summary is None and
    surface the error string in a footer.
    """
    if not items:
        return None, "no items to summarize"

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, "GEMINI_API_KEY not set"

    prompt = (
        SYSTEM_INSTRUCTIONS
        + "\n\nHere are today's new Wing Chun items:\n\n"
        + _format_items_for_prompt(items)
        + "\n\nWrite the summary now."
    )

    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]}
        ],
        "generationConfig": {
            "temperature": 0.7,
            # 2.5-flash defaults to dynamic 'thinking' that eats output
            # budget; turn it off and give a roomy ceiling for prose.
            "maxOutputTokens": 800,
            "topP": 0.95,
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    url = ENDPOINT_TMPL.format(model=model, key=api_key)

    try:
        resp = _post_json(url, payload)
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8")[:500]
        except Exception:
            detail = ""
        msg = f"Gemini HTTP {e.code}: {e.reason}"
        if detail:
            # Try to pull a clean error message out of the JSON.
            try:
                j = json.loads(detail)
                err = j.get("error", {})
                if isinstance(err, dict) and err.get("message"):
                    msg = f"Gemini HTTP {e.code}: {err['message']}"
            except Exception:
                msg = f"{msg} ({detail[:200]})"
        log.warning("Gemini call failed: %s", msg)
        return None, msg
    except urllib.error.URLError as e:
        msg = f"Gemini network error: {e.reason}"
        log.warning("%s", msg)
        return None, msg
    except TimeoutError:
        msg = f"Gemini request timed out after {REQUEST_TIMEOUT}s"
        log.warning("%s", msg)
        return None, msg
    except Exception as e:
        msg = f"Gemini unexpected error: {type(e).__name__}: {e}"
        log.exception("Gemini call raised")
        return None, msg

    try:
        text = _extract_text(resp)
    except Exception as e:
        log.warning("Gemini response unusable: %s", e)
        return None, f"Gemini returned no text: {e}"

    # Defensive cleanup.
    text = text.strip().strip("`").strip()
    if not text:
        return None, "Gemini returned an empty summary"
    return text, None
