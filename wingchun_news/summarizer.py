"""LLM-driven Top 10 ranking + summary via Google Gemini, with fallbacks.

One combined call returns BOTH:
  - the indices of the 10 most useful items (in ranked order), and
  - a 2-4 sentence summary

The caller falls back to the heuristic ranker / heuristic summary if the
LLM call fails or its output is unusable.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request

from .sources._common import Item

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-2.5-flash"
ENDPOINT_TMPL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent?key={key}"
)
# We feed Gemini the entire candidate pool (commerce already filtered out).
# Cap defensively so a runaway feed can't blow the prompt budget.
MAX_CANDIDATES = 200
REQUEST_TIMEOUT = 30
TOP_N = 10


RANK_INSTRUCTIONS = (
    "You are an expert Wing Chun practitioner curating a daily news email "
    "for fellow students. From the numbered list of items below, pick the "
    "10 most genuinely useful items for a Wing Chun practitioner.\n\n"
    "Strongly prefer:\n"
    "  - technique discussions, drills, principles, footwork, chi sao, "
    "forms (Siu Nim Tao, Chum Kiu, Biu Tze), wooden dummy work\n"
    "  - lineage/history pieces (Ip Man, Bruce Lee, Wong Shun Leung, etc.)\n"
    "  - thoughtful community questions and answers from r/wingchun\n"
    "  - serious instructional videos, demos, seminars, and class reviews\n"
    "  - notable cultural events (premieres, gatherings, documentaries)\n\n"
    "Avoid / deprioritize:\n"
    "  - false-positive name collisions where Wing/Tsun/Chun is a person's "
    "name (e.g. footballers on Transfermarkt, businesspeople, obituaries) "
    "or a place name unrelated to the martial art\n"
    "  - generic listicles ('Top 10 martial arts')\n"
    "  - clickbait / unrelated kung fu content\n\n"
    "Also write a 2-4 sentence opening summary (60-110 words, plain prose, "
    "no markdown, no emojis, no bullet lists, warm and knowledgeable tone "
    "like a senior student to fellow practitioners). The summary must "
    "describe the top picks you actually chose. Do not start with 'Hello' "
    "or 'Today'. End with a short forward-looking line.\n\n"
    "Return STRICT JSON only, no prose, no code fences. Schema:\n"
    "{\n"
    '  "top": [<int id>, ... up to 10 items, ranked best first],\n'
    '  "reasons": {"<id>": "<one short sentence on why it made the list>"},\n'
    '  "summary": "<the opening summary>"\n'
    "}\n"
    "Use only ids that appear in the input. Do not invent items."
)


def _format_candidates(items: list[Item]) -> str:
    lines = []
    for i, it in enumerate(items[:MAX_CANDIDATES], 1):
        summary = (it.summary or "").strip().replace("\n", " ")
        if len(summary) > 180:
            summary = summary[:177].rstrip() + "..."
        line = f"{i}. [{it.source}] {it.title}"
        if summary:
            line += f" — {summary}"
        lines.append(line)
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
    parts = cand.get("content", {}).get("parts", []) or []
    text_parts = [p.get("text", "") for p in parts if p.get("text")]
    if not text_parts:
        finish = cand.get("finishReason", "unknown")
        raise ValueError(f"empty response (finishReason={finish})")
    return "".join(text_parts).strip()


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    # ```json ... ``` or ``` ... ```
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    return text


def _parse_response(text: str, n_candidates: int):
    """Parse Gemini JSON response into (top_ids, reasons, summary).

    Raises ValueError on bad data.
    """
    cleaned = _strip_code_fences(text)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"non-JSON response: {e}") from e

    if not isinstance(data, dict):
        raise ValueError("response was not a JSON object")

    raw_top = data.get("top")
    if not isinstance(raw_top, list) or not raw_top:
        raise ValueError("missing or empty 'top' array")
    top_ids: list[int] = []
    seen_ids: set[int] = set()
    for v in raw_top:
        try:
            i = int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= i <= n_candidates and i not in seen_ids:
            top_ids.append(i)
            seen_ids.add(i)
        if len(top_ids) >= TOP_N:
            break
    if not top_ids:
        raise ValueError("'top' contained no valid candidate ids")

    summary = data.get("summary")
    if not isinstance(summary, str) or len(summary.strip()) < 20:
        raise ValueError("missing or too-short 'summary'")
    summary = summary.strip().strip("`").strip()

    raw_reasons = data.get("reasons") or {}
    reasons: dict[int, str] = {}
    if isinstance(raw_reasons, dict):
        for k, v in raw_reasons.items():
            try:
                rid = int(k)
            except (TypeError, ValueError):
                continue
            if rid in seen_ids and isinstance(v, str) and v.strip():
                reasons[rid] = v.strip()

    return top_ids, reasons, summary


def rank_and_summarize(candidates: list[Item], *,
                       model: str = DEFAULT_MODEL,
                       ) -> tuple[list[tuple[Item, str]] | None,
                                  str | None,
                                  str | None]:
    """Ask Gemini to pick the top 10 and write the summary in one call.

    Returns (top_picks, summary, error). On success, error is None and
    top_picks is a list of (item, reason) tuples ranked best-first
    (length up to TOP_N). On failure, both top_picks and summary are None
    and error is a short human-readable message.
    """
    if not candidates:
        return None, None, "no candidates"

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None, None, "GEMINI_API_KEY not set"

    n = min(len(candidates), MAX_CANDIDATES)
    prompt = (
        RANK_INSTRUCTIONS
        + f"\n\nCandidates ({n} items, ids 1..{n}):\n\n"
        + _format_candidates(candidates)
        + "\n\nReturn the JSON now."
    )

    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]}
        ],
        "generationConfig": {
            "temperature": 0.4,
            "topP": 0.95,
            "maxOutputTokens": 2000,
            # Disable 2.5-flash dynamic thinking so output budget goes to JSON.
            "thinkingConfig": {"thinkingBudget": 0},
            "responseMimeType": "application/json",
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
            try:
                j = json.loads(detail)
                err = j.get("error", {})
                if isinstance(err, dict) and err.get("message"):
                    msg = f"Gemini HTTP {e.code}: {err['message']}"
            except Exception:
                msg = f"{msg} ({detail[:200]})"
        log.warning("Gemini call failed: %s", msg)
        return None, None, msg
    except urllib.error.URLError as e:
        msg = f"Gemini network error: {e.reason}"
        log.warning("%s", msg)
        return None, None, msg
    except TimeoutError:
        msg = f"Gemini request timed out after {REQUEST_TIMEOUT}s"
        log.warning("%s", msg)
        return None, None, msg
    except Exception as e:
        msg = f"Gemini unexpected error: {type(e).__name__}: {e}"
        log.exception("Gemini call raised")
        return None, None, msg

    try:
        text = _extract_text(resp)
    except Exception as e:
        return None, None, f"Gemini returned no text: {e}"

    try:
        top_ids, reasons, summary = _parse_response(text, n)
    except ValueError as e:
        log.warning("Gemini response unusable: %s | text=%r", e, text[:300])
        return None, None, f"unparseable Gemini output: {e}"

    top_picks: list[tuple[Item, str]] = []
    for i in top_ids:
        item = candidates[i - 1]
        top_picks.append((item, reasons.get(i, "")))

    return top_picks, summary, None


# --- Backwards-compat shim --------------------------------------------------
# Older callers used generate_summary(items) returning (summary, error).
# Keep that name working in case anything still imports it.
def generate_summary(items: list[Item], *,
                     model: str = DEFAULT_MODEL,
                     ) -> tuple[str | None, str | None]:
    top, summary, err = rank_and_summarize(items, model=model)
    return summary, err
