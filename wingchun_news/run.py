"""Pipeline entrypoint: python -m wingchun_news.run

Flags:
  --preview        Skip dedup; render a digest of everything currently
                   collected (does not update seen.json). Useful for one-off
                   sends/test emails.
  --to=ADDR        Override EMAIL_TO for this run only.
  --limit=N        Cap items in the digest (after sort, newest first).
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from .dedup import filter_new, load_seen, prune_old, save_seen
from .render import render_digest
from .sender import send_email
from .sources import (
    fetch_blogs,
    fetch_google_news,
    fetch_reddit,
    fetch_youtube,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"
OUTBOX_DIR = PROJECT_ROOT / "outbox"
SEEN_PATH = DATA_DIR / "seen.json"


def setup_logging() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handlers = [
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOGS_DIR / "run.log"),
    ]
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def collect_all() -> tuple[list, list[str]]:
    """Run all sources. Returns (items, failed_sources)."""
    log = logging.getLogger("wingchun_news.run")
    items: list = []
    failed: list[str] = []

    for label, fn in [
        ("Google News", fetch_google_news),
        ("YouTube / Video", fetch_youtube),
        ("Reddit", fetch_reddit),
    ]:
        try:
            new = fn()
            log.info("source %s -> %d items", label, len(new))
            items.extend(new)
        except Exception as e:
            log.exception("source %s failed: %s", label, e)
            failed.append(label)

    # Blogs returns (items, failed_labels)
    try:
        blog_items, blog_failed = fetch_blogs()
        log.info("source Blogs -> %d items (%d failed candidates)",
                 len(blog_items), len(blog_failed))
        items.extend(blog_items)
        failed.extend(blog_failed)
    except Exception as e:
        log.exception("blogs source failed: %s", e)
        failed.append("Blogs (all)")

    return items, failed


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Wing Chun news aggregator")
    p.add_argument("--preview", action="store_true",
                   help="Skip dedup; render all collected items. Does not "
                        "update seen.json.")
    p.add_argument("--to", default=None, help="Override recipient address.")
    p.add_argument("--limit", type=int, default=None,
                   help="Cap items in the digest.")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    setup_logging()
    log = logging.getLogger("wingchun_news.run")
    now = datetime.now(timezone.utc)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)

    log.info("=== wingchun-news run @ %s (preview=%s, to=%s) ===",
             now.isoformat(), args.preview, args.to or "<env>")

    items, failed = collect_all()
    log.info("collected total: %d items", len(items))

    seen = load_seen(SEEN_PATH)
    seen = prune_old(seen, now=now)

    if args.preview:
        new_items = list(items)
        updated_seen = seen  # don't mutate
        log.info("preview mode: skipping dedup, %d items", len(new_items))
    else:
        new_items, updated_seen = filter_new(items, seen)
        log.info("new after dedup: %d (seen total: %d)",
                 len(new_items), len(updated_seen))

    # Sort newest first across all
    new_items.sort(
        key=lambda x: x.published or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    if args.limit:
        new_items = new_items[: args.limit]
        log.info("limited to %d items", len(new_items))

    html = render_digest(new_items, now=now)
    label = "preview" if args.preview else "new"
    subject = f"Wing Chun Daily — {len(new_items)} {label} item{'s' if len(new_items)!=1 else ''} ({now.strftime('%b %-d')})"
    out_path = send_email(subject, html, outbox=OUTBOX_DIR, now=now,
                          to_override=args.to)

    if not args.preview:
        save_seen(SEEN_PATH, updated_seen)

    # Summary to stdout
    print()
    print(f"Wing Chun News — {now.strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"  collected:   {len(items)}")
    print(f"  new:         {len(new_items)}")
    print(f"  digest:      {out_path}")
    if failed:
        print(f"  failed src:  {len(failed)}")
        for f in failed:
            print(f"    - {f}")

    # Top 5 preview
    if new_items:
        print("\n  Top items:")
        for it in new_items[:5]:
            print(f"    • [{it.source}] {it.title[:90]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
