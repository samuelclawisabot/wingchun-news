"""Email sending via SMTP (with stub fallback when not configured).

Loads SMTP settings from environment variables. If a `.env` file exists at the
project root, its KEY=VALUE pairs are loaded into the process environment
before sending.

Required env vars for real delivery:
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, EMAIL_FROM, EMAIL_TO

If any are missing, falls back to stub mode (writes HTML to outbox only).
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

log = logging.getLogger(__name__)

ENV_VARS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASS",
            "EMAIL_FROM", "EMAIL_TO")


def _load_dotenv(project_root: Path) -> None:
    """Minimal .env loader (no external dep). Skips comments and blanks."""
    env_path = project_root / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        # don't override values already in env
        os.environ.setdefault(key, value)


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _write_outbox(html_body: str, outbox: Path,
                  now: datetime) -> Path:
    outbox.mkdir(parents=True, exist_ok=True)
    out_path = outbox / f"{now.strftime('%Y-%m-%d')}.html"
    out_path.write_text(html_body)
    return out_path


def send_email(subject: str, html_body: str, *, outbox: Path,
               now: datetime | None = None,
               to_override: str | None = None) -> Path:
    """Send the digest by SMTP if configured, else stub to outbox.

    Always writes a copy of the HTML to outbox/YYYY-MM-DD.html for archival.
    Returns the outbox path.

    `to_override` lets callers (e.g. one-off CLI) target a specific recipient
    without changing EMAIL_TO in the environment.
    """
    now = now or datetime.now(timezone.utc)
    _load_dotenv(_project_root())

    out_path = _write_outbox(html_body, outbox, now)

    cfg = {k: os.environ.get(k) for k in ENV_VARS}
    if to_override:
        cfg["EMAIL_TO"] = to_override

    missing = [k for k, v in cfg.items() if not v]
    if missing:
        log.info("SMTP not fully configured (missing %s); stub-only. "
                 "Digest written to %s", missing, out_path)
        return out_path

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["EMAIL_FROM"]
    msg["To"] = cfg["EMAIL_TO"]
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain="wingchun-news.local")
    # Plain-text fallback for clients that won't render HTML.
    msg.set_content(
        f"{subject}\n\n"
        "Your email client doesn't appear to render HTML. "
        "Open the digest in an HTML-capable client to see formatted content.\n"
    )
    msg.add_alternative(html_body, subtype="html")

    host = cfg["SMTP_HOST"]
    port = int(cfg["SMTP_PORT"])
    user = cfg["SMTP_USER"]
    password = cfg["SMTP_PASS"]

    log.info("connecting SMTP %s:%d as %s -> %s", host, port, user, cfg["EMAIL_TO"])
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as s:
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.ehlo()
            s.starttls(context=context)
            s.ehlo()
            s.login(user, password)
            s.send_message(msg)

    log.info("email sent | subject=%r | to=%s | archived=%s",
             subject, cfg["EMAIL_TO"], out_path)
    return out_path
