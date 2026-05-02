# Wing Chun News Aggregator

A small Python pipeline that pulls Wing Chun / Wing Tsun / Ving Tsun news from
Google News, Reddit, video coverage, and select blog feeds, deduplicates new
stories against a 30-day rolling window, and renders a polished HTML email
digest. Email sending is currently stubbed — the digest is written to
`outbox/YYYY-MM-DD.html` and would be emailed once SMTP is wired up.

## Project layout

```
wingchun-news/
├── wingchun_news/
│   ├── __init__.py
│   ├── run.py              # `python -m wingchun_news.run`
│   ├── dedup.py            # URL + fuzzy-title dedup, 30-day window
│   ├── render.py           # Jinja2 HTML render
│   ├── sender.py           # send_email() — stubbed to outbox/
│   └── sources/
│       ├── _common.py      # Item dataclass, feed parsing helpers
│       ├── google_news.py  # Google News RSS (Wing Chun / Wing Tsun / Ving Tsun)
│       ├── youtube.py      # Video-biased Google News searches
│       ├── reddit.py       # r/wingchun + filtered r/martialarts
│       └── blogs.py        # Best-effort blog feeds
├── templates/
│   └── digest.html.j2      # Email template (inline CSS, email-safe)
├── data/                   # data/seen.json (created on first run)
├── logs/                   # run.log + cron.log
├── outbox/                 # rendered digests
└── README.md
```

## Setup

```bash
cd /home/ubuntu/.openclaw/workspace/projects/wingchun-news
python3 -m venv .venv
.venv/bin/pip install feedparser beautifulsoup4 requests python-dateutil jinja2 rapidfuzz
```

## Run manually

```bash
.venv/bin/python -m wingchun_news.run
```

Prints a summary like:

```
Wing Chun News — 2026-05-02 16:42 UTC
  collected:   137
  new:         118
  digest:      /.../outbox/2026-05-02.html
  Top items:
    • [Google News] ...
```

Open `outbox/<date>.html` in a browser to preview the digest.

## Daily cron

Suggested crontab line (runs at 08:00 daily):

```cron
0 8 * * * cd /home/ubuntu/.openclaw/workspace/projects/wingchun-news && .venv/bin/python -m wingchun_news.run >> logs/cron.log 2>&1
```

Install with `crontab -e` and append the line.

## Enabling real email delivery

`wingchun_news/sender.py` currently writes the digest to `outbox/` and logs
"email would be sent". To enable real delivery, implement SMTP send in
`send_email()` using these env vars:

- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USER`
- `SMTP_PASS`
- `EMAIL_FROM`
- `EMAIL_TO`

A starting point with `smtplib` / `email.message.EmailMessage` is left as a
TODO at the top of `sender.py`.

## Dedup behavior

- Persistent store: `data/seen.json` mapping normalized URL → metadata.
- URL normalization: lowercased host, fragment removed, `utm_*` / `fbclid` /
  `gclid` / `mc_cid` / `mc_eid` / `_ga` query params stripped.
- Fuzzy: `rapidfuzz.fuzz.token_set_ratio >= 88` against titles seen in the
  past 30 days.
- 30-day rolling window — older entries are pruned each run.

## Sources

| Source | What |
| --- | --- |
| Google News RSS | "Wing Chun", "Wing Tsun", "Ving Tsun" |
| YouTube / Video | Google News with video-biased queries |
| r/wingchun | Reddit RSS (no filter — all posts) |
| r/martialarts | Reddit RSS (filtered to titles mentioning Wing Chun terms) |
| Wing Chun Life / News / Illustrated / Everything Wing Chun | Best-effort blog feeds — silently skipped if unavailable |
